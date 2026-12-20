"""S0 specification review pipeline with read-only user source preservation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from orchestrator.contracts import ContractError
from orchestrator.contracts.common import sha256_bytes
from orchestrator.event_store import EventStore
from orchestrator.input_mapping import build_input_mapping

from agents.providers import LLMProvider
from agents.runner import run_agent

SOURCE_DIR = Path("inputs") / "source"
ANALYSIS_DIR = Path("analysis")


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def _write_readonly_source(path: Path, content: str) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        existing = path.read_text(encoding="utf-8")
        if existing != content:
            raise ContractError(
                "SOURCE_OVERWRITE_FORBIDDEN",
                "Refusing to overwrite existing user source content",
                {
                    "field": "source",
                    "path": str(path),
                    "fix": "Create a new run/workspace instead of rewriting original input",
                },
            )
    else:
        path.write_text(content, encoding="utf-8")
    digest = sha256_text(path.read_text(encoding="utf-8"))
    return {"path": path.as_posix(), "sha256": digest, "readonly": True}


def prepare_user_inputs(
    workspace: Path | str,
    *,
    requirement_text: str | None = None,
    spec_text: str | None = None,
) -> dict[str, Any]:
    """Materialize user source under inputs/source/ without overwriting it."""

    root = Path(workspace).resolve()
    result: dict[str, Any] = {}
    if requirement_text is not None:
        result["requirement"] = _write_readonly_source(
            root / SOURCE_DIR / "requirement.md", requirement_text
        )
    if spec_text is not None:
        result["spec"] = _write_readonly_source(
            root / SOURCE_DIR / "spec.md", spec_text
        )
    return result


def verify_sources_unchanged(
    workspace: Path | str, sources: Mapping[str, Mapping[str, Any]]
) -> bool:
    root = Path(workspace).resolve()
    for item in sources.values():
        path = Path(item["path"])
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            return False
        if sha256_text(path.read_text(encoding="utf-8")) != item["sha256"]:
            return False
    return True


def run_s0_pipeline(
    *,
    store: EventStore,
    run_id: str,
    provider: LLMProvider,
    workspace: Path | str,
    requirement_text: str | None = None,
    spec_text: str | None = None,
    has_rtl: bool = False,
    skip_s0: bool = False,
    skip_s1: bool = False,
    skip_s0_reason: str | None = None,
    skip_s1_reason: str | None = None,
    context_layers: Mapping[str, Sequence[Any]] | None = None,
    budgets: Mapping[str, int] | None = None,
    run_options: Mapping[str, Any] | None = None,
    feedback_directives: Sequence[Any] = (),
    feedback_round: int = 1,
    prompt_override_dir: Path | str | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    mapping = build_input_mapping(
        has_requirement=requirement_text is not None,
        has_spec=spec_text is not None,
        has_rtl=has_rtl,
        skip_s0=skip_s0,
        skip_s1=skip_s1,
        skip_s0_reason=skip_s0_reason,
        skip_s1_reason=skip_s1_reason,
    )
    root = Path(workspace).resolve()
    sources = prepare_user_inputs(
        root, requirement_text=requirement_text, spec_text=spec_text
    )
    base = {
        "input_mapping": mapping,
        "sources": sources,
        "source_readonly": True,
        "requirement_text": requirement_text,
        "spec_text": spec_text,
    }
    if mapping["s0_mode"] == "SKIPPED":
        return {
            **base,
            "source_unchanged": verify_sources_unchanged(root, sources),
            "agent_result": None,
            "output_path": None,
        }

    inputs = {
        "mode": mapping["s0_mode"],
        "requirements": requirement_text or "",
        "spec": spec_text or "",
    }
    result = run_agent(
        "spec_review",
        store=store,
        run_id=run_id,
        stage="S0",
        provider=provider,
        inputs=inputs,
        context_layers=context_layers,
        budgets=budgets,
        run_options=run_options,
        workspace=root,
        feedback_directives=feedback_directives,
        feedback_round=feedback_round,
        prompt_override_dir=prompt_override_dir,
        timestamp=timestamp,
    )
    output_path: Path | None = None
    if result["output"] is not None:
        output_dir = root / ANALYSIS_DIR
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / "spec_review.json"
        if output_path.exists():
            raise ContractError(
                "OUTPUT_OVERWRITE_FORBIDDEN",
                "Refusing to overwrite existing analysis output",
                {
                    "field": "output_path",
                    "path": str(output_path),
                    "fix": "Use a new workspace/attempt directory",
                },
            )
        output_path.write_text(
            json.dumps(result["output"], ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
    return {
        **base,
        "source_unchanged": verify_sources_unchanged(root, sources),
        "agent_result": result,
        "output_path": str(output_path) if output_path else None,
    }
