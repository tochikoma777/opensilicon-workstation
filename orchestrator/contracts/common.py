"""Shared canonicalization, hashing, and JSON Schema validation helpers."""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from importlib import resources
import json
import re
from typing import Any, Mapping

from jsonschema import Draft202012Validator, FormatChecker

SCHEMA_FILES = {
    "run_manifest": "run_manifest.schema.json",
    "run_event": "run_event.schema.json",
    "evidence_bundle": "evidence_bundle.schema.json",
}
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
SAFE_URI_PATTERN = re.compile(
    r"^(?![A-Za-z][A-Za-z0-9+.-]*:)(?!/)(?!.*(?:^|/)\.\.(?:/|$))[^\\]+$"
)


class ContractError(ValueError):
    """A contract violation with the API error shape {code, message, detail}."""

    def __init__(self, code: str, message: str, detail: Mapping[str, Any]):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.detail = dict(detail)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "detail": self.detail}


def canonical_json_bytes(value: Any) -> bytes:
    """Return deterministic UTF-8 JSON suitable for hashing."""
    try:
        rendered = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ContractError(
            "INVALID_JSON_VALUE",
            "Value cannot be canonicalized as JSON",
            {"fix": "Use finite JSON values only", "cause": str(exc)},
        ) from exc
    return rendered.encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return sha256(value).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))


@lru_cache(maxsize=None)
def load_schema(name: str) -> Mapping[str, Any]:
    filename = SCHEMA_FILES[name]
    path = resources.files("orchestrator").joinpath("schemas", filename)
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema


def validate_schema(instance: Any, schema_name: str) -> None:
    validator = Draft202012Validator(
        load_schema(schema_name), format_checker=FormatChecker()
    )
    errors = sorted(
        validator.iter_errors(instance),
        key=lambda error: (len(error.absolute_path), list(map(str, error.absolute_path))),
    )
    if not errors:
        return
    error = errors[0]
    field = "/" + "/".join(str(part) for part in error.absolute_path)
    raise ContractError(
        "SCHEMA_INVALID",
        f"{schema_name} failed schema validation",
        {
            "field": field or "/",
            "issue": error.message,
            "fix": f"Provide a value matching the schema at {field or '/'}",
        },
    )


def ensure_utc_timestamp(value: str, field: str) -> None:
    if "T" not in value:
        raise ContractError(
            "INVALID_TIMESTAMP",
            f"{field} must be an RFC 3339 timestamp",
            {"field": field, "fix": "Use YYYY-MM-DDTHH:MM:SSZ or a +00:00 offset"},
        )
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ContractError(
            "INVALID_TIMESTAMP",
            f"{field} must be an RFC 3339 timestamp",
            {"field": field, "fix": "Use YYYY-MM-DDTHH:MM:SSZ"},
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ContractError(
            "NON_UTC_TIMESTAMP",
            f"{field} must use UTC",
            {"field": field, "fix": "Use Z or +00:00"},
        )


def ensure_sha256(value: str, field: str) -> None:
    if not SHA256_PATTERN.fullmatch(value):
        raise ContractError(
            "INVALID_SHA256",
            f"{field} must be a lowercase SHA-256 hex digest",
            {"field": field, "fix": "Provide 64 lowercase hexadecimal characters"},
        )


def ensure_safe_uri(value: str, field: str) -> None:
    if not SAFE_URI_PATTERN.fullmatch(value):
        raise ContractError(
            "UNSAFE_URI",
            f"{field} must be a relative path without traversal or schemes",
            {
                "field": field,
                "fix": "Use a relative bundle path without '..', backslashes, or URL schemes",
            },
        )
