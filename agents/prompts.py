"""Externalized versioned prompt loader with user override support."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from orchestrator.contracts.common import ContractError, sha256_json

PROMPTS_DIR = Path(__file__).with_name("prompts")
PROMPT_NAMES = ("spec_review", "rtl_gen", "test_gen")


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: str
    agent: str
    description: str
    system_prompt: str
    user_template: str
    output_schema: str
    temperature: float
    seed: int
    max_retries: int
    max_feedback_rounds: int
    source_path: str
    prompt_template_hash: str

    def render(self, **values: Any) -> str:
        try:
            return self.user_template.format(**values)
        except KeyError as exc:
            raise ContractError(
                "PROMPT_RENDER_ERROR",
                f"Prompt template placeholder is missing: {exc}",
                {
                    "field": "user_template",
                    "prompt": self.name,
                    "fix": "Provide all template variables",
                },
            ) from exc


@lru_cache(maxsize=None)
def _read_yaml(path: str) -> dict[str, Any]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ContractError(
            "INVALID_PROMPT_TEMPLATE",
            f"Prompt YAML must be an object: {path}",
            {"field": "prompt", "fix": "Use a YAML mapping"},
        )
    return data


def load_prompt(
    name: str, *, override_dir: Path | str | None = None
) -> PromptTemplate:
    """Load a prompt YAML; ~/.osw/prompts/<name>.yaml overrides shipped fields."""

    if name not in PROMPT_NAMES:
        raise ContractError(
            "UNKNOWN_PROMPT",
            f"Unknown prompt template: {name}",
            {"field": "name", "fix": f"Use one of {PROMPT_NAMES}"},
        )
    shipped_path = PROMPTS_DIR / f"{name}.yaml"
    data = dict(_read_yaml(str(shipped_path)))
    source_path = shipped_path
    override_root = (
        Path(override_dir)
        if override_dir is not None
        else Path.home() / ".osw" / "prompts"
    )
    override_path = override_root / f"{name}.yaml"
    if override_path.is_file():
        override = _read_yaml(str(override_path))
        data.update(override)
        source_path = override_path

    required = (
        "version",
        "agent",
        "system_prompt",
        "user_template",
        "output_schema",
    )
    missing = [field for field in required if not data.get(field)]
    if missing:
        raise ContractError(
            "INVALID_PROMPT_TEMPLATE",
            f"Prompt template {name} is missing fields: {missing}",
            {"field": "prompt", "missing": missing, "fix": "Fill required template fields"},
        )
    hash_fields = {
        "name": name,
        "version": str(data["version"]),
        "agent": data["agent"],
        "system_prompt": data["system_prompt"],
        "user_template": data["user_template"],
        "output_schema": data["output_schema"],
    }
    return PromptTemplate(
        name=name,
        version=str(data["version"]),
        agent=str(data["agent"]),
        description=str(data.get("description", "")),
        system_prompt=str(data["system_prompt"]),
        user_template=str(data["user_template"]),
        output_schema=str(data["output_schema"]),
        temperature=float(data.get("temperature", 0.0)),
        seed=int(data.get("seed", 0)),
        max_retries=int(data.get("max_retries", 1)),
        max_feedback_rounds=int(data.get("max_feedback_rounds", 2)),
        source_path=str(source_path),
        prompt_template_hash=sha256_json(hash_fields),
    )
