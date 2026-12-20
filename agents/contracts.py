"""Agent output schemas, invocation audit records, and feedback pairing."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any, Iterable, Mapping

from jsonschema import Draft202012Validator, FormatChecker

from orchestrator.contracts.common import ContractError, sha256_json

AGENT_NAMES = {
    "spec_review": "SpecReview",
    "rtl_gen": "RTLGen",
    "test_gen": "TestGen",
}
AGENT_NAME_BY_CLASS = {value: key for key, value in AGENT_NAMES.items()}
TOOL_SCHEMA_VERSION = "1.0"
SAFE_RELATIVE_PATH = re.compile(r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*$")
RESPONSE_STATUSES = ("fixed", "unable", "needs_human")
INVOCATION_STATUSES = ("succeeded", "degraded_manual", "failed")

_SCHEMA_DIR = Path(__file__).with_name("schemas")


@lru_cache(maxsize=None)
def load_agent_schema(agent_name: str) -> dict[str, Any]:
    if agent_name not in AGENT_NAMES:
        raise ContractError(
            "UNKNOWN_AGENT",
            f"Unknown agent: {agent_name}",
            {"field": "agent", "fix": f"Use one of {sorted(AGENT_NAMES)}"},
        )
    path = _SCHEMA_DIR / f"{agent_name}.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema


def _pointer(path_parts: Iterable[Any]) -> str:
    parts = [str(part).replace("~", "~0").replace("/", "~1") for part in path_parts]
    return "/" + "/".join(parts) if parts else "/"


def _validate_safe_path(value: Any, field: str, agent_name: str) -> None:
    if (
        not isinstance(value, str)
        or not SAFE_RELATIVE_PATH.fullmatch(value)
        or ".." in Path(value).parts
    ):
        raise ContractError(
            "AGENT_PATH_UNSAFE",
            "Agent output path must be a safe relative path",
            {
                "agent": agent_name,
                "field": field,
                "fix": "Use a relative path inside the workspace without '..'",
            },
        )


def _directive_id(directive: Any) -> str:
    if isinstance(directive, str):
        return directive
    if isinstance(directive, Mapping):
        for key in ("annotation_id", "id"):
            value = directive.get(key)
            if isinstance(value, str) and value:
                return value
    raise ContractError(
        "INVALID_FEEDBACK_DIRECTIVE",
        "Each feedback directive requires a non-empty annotation_id",
        {"field": "feedback_directives", "fix": "Pass directive dicts with annotation_id"},
    )


def validate_agent_output(
    agent_name: str,
    output: Any,
    *,
    feedback_directives: Iterable[Any] = (),
) -> dict[str, Any]:
    """Validate structured agent output and required feedback-response pairing."""

    schema = load_agent_schema(agent_name)
    if not isinstance(output, Mapping):
        raise ContractError(
            "AGENT_SCHEMA_INVALID",
            "Agent output must be a JSON object",
            {"agent": agent_name, "field": "/", "issue": "expected object"},
        )
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(output), key=lambda item: list(item.path))
    if errors:
        first = errors[0]
        raise ContractError(
            "AGENT_SCHEMA_INVALID",
            f"{agent_name} output does not match schema",
            {
                "agent": agent_name,
                "field": _pointer(first.absolute_path),
                "issue": first.message,
                "fix": "Return JSON matching agents/schemas/*.schema.json",
            },
        )

    if agent_name == "rtl_gen":
        for index, item in enumerate(output["files"]):
            _validate_safe_path(item["path"], f"/files/{index}/path", agent_name)
    elif agent_name == "test_gen":
        for index, item in enumerate(output["tests"]):
            _validate_safe_path(item["file"], f"/tests/{index}/file", agent_name)

    responses = output.get("responses", [])
    seen: dict[str, str] = {}
    for index, response in enumerate(responses):
        annotation_id = response["annotation_id"]
        if annotation_id in seen:
            raise ContractError(
                "DUPLICATE_AGENT_RESPONSE",
                "Agent returned more than one response for a directive",
                {
                    "agent": agent_name,
                    "field": f"/responses/{index}/annotation_id",
                    "annotation_id": annotation_id,
                    "fix": "Return exactly one response per annotation",
                },
            )
        seen[annotation_id] = response["status"]
    required = [_directive_id(item) for item in feedback_directives]
    missing = sorted({item for item in required if item not in seen})
    if missing:
        raise ContractError(
            "MISSING_AGENT_RESPONSE",
            "Agent output must answer every @agent directive",
            {
                "agent": agent_name,
                "field": "/responses",
                "missing": missing,
                "fix": "Add fixed/unable/needs_human responses for every directive",
            },
        )
    return dict(output)


INVOCATION_REQUIRED_FIELDS = (
    "invocation_id",
    "run_id",
    "stage",
    "agent",
    "context_digest",
    "provider",
    "model",
    "temperature",
    "seed",
    "prompt_version",
    "prompt_template_hash",
    "tool_schema_version",
    "tool_calls",
    "validation",
    "output_digest",
    "prompt_tokens",
    "completion_tokens",
    "cost_est",
    "status",
    "degraded",
    "failure_reason",
)


def create_agent_invocation(**fields: Any) -> dict[str, Any]:
    missing = [name for name in INVOCATION_REQUIRED_FIELDS if name not in fields]
    if missing:
        raise ContractError(
            "AGENT_INVOCATION_INVALID",
            "AgentInvocation is missing required fields",
            {"missing": missing, "fix": "Provide all AgentInvocation fields"},
        )
    invocation = dict(fields)
    if invocation["status"] not in INVOCATION_STATUSES:
        raise ContractError(
            "AGENT_INVOCATION_INVALID",
            f"Unsupported invocation status: {invocation['status']!r}",
            {"field": "status", "fix": f"Use one of {INVOCATION_STATUSES}"},
        )
    if not isinstance(invocation["degraded"], bool):
        raise ContractError(
            "AGENT_INVOCATION_INVALID",
            "degraded must be a boolean",
            {"field": "degraded", "fix": "Pass true or false"},
        )
    for field in ("prompt_tokens", "completion_tokens"):
        value = invocation[field]
        if value is not None and (
            not isinstance(value, int) or isinstance(value, bool) or value < 0
        ):
            raise ContractError(
                "AGENT_INVOCATION_INVALID",
                f"{field} must be a non-negative integer or null",
                {"field": field, "fix": "Use measured token counts or null"},
            )
    cost = invocation["cost_est"]
    if cost is not None and (
        not isinstance(cost, (int, float)) or isinstance(cost, bool) or cost < 0
    ):
        raise ContractError(
            "AGENT_INVOCATION_INVALID",
            "cost_est must be a non-negative number or null",
            {"field": "cost_est", "fix": "Use measured cost or null"},
        )
    if not isinstance(invocation["tool_calls"], list):
        raise ContractError(
            "AGENT_INVOCATION_INVALID",
            "tool_calls must be a list",
            {"field": "tool_calls", "fix": "Use a list of normalized tool call records"},
        )
    if not isinstance(invocation["validation"], Mapping):
        raise ContractError(
            "AGENT_INVOCATION_INVALID",
            "validation must be an object",
            {"field": "validation", "fix": "Include validation result"},
        )
    if invocation["output_digest"] is not None:
        digest = invocation["output_digest"]
        if not isinstance(digest, str) or len(digest) != 64:
            raise ContractError(
                "AGENT_INVOCATION_INVALID",
                "output_digest must be a sha256 hex digest or null",
                {"field": "output_digest", "fix": "Use sha256 hex or null"},
            )
        bytes.fromhex(digest)
    return invocation


def validate_agent_invocation(invocation: Mapping[str, Any]) -> None:
    required = [name for name in INVOCATION_REQUIRED_FIELDS if name not in invocation]
    if required:
        raise ContractError(
            "AGENT_INVOCATION_INVALID",
            "AgentInvocation is missing required fields",
            {"missing": required, "fix": "Record all AgentInvocation fields"},
        )
    create_agent_invocation(**{key: invocation[key] for key in INVOCATION_REQUIRED_FIELDS})


def output_digest(output: Mapping[str, Any]) -> str:
    return sha256_json(output)
