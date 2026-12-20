"""Four-layer context budget enforcement and transparent trimming (M1)."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Mapping, Sequence

from orchestrator.contracts.common import ContractError, sha256_json

DEFAULT_BUDGETS = {
    "core": 20000,
    "reference": 5000,
    "history": 3000,
    "feedback": 2000,
}
LAYER_ORDER = ("core", "reference", "history", "feedback")
TRIM_ORDER = ("history", "reference")


class ContextBudgetError(ContractError):
    """Raised when context cannot fit its layer budget safely."""


def estimate_tokens(content: Any) -> int:
    """Deterministic heuristic token estimate (ceil(chars / 4))."""

    if content is None:
        return 0
    if isinstance(content, str):
        text = content
    else:
        text = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if not text:
        return 0
    return (len(text) + 3) // 4


@dataclass(frozen=True)
class ContextItem:
    id: str
    content: Any
    key: bool = False
    tokens: int | None = None

    def __post_init__(self) -> None:
        if self.tokens is None:
            object.__setattr__(self, "tokens", estimate_tokens(self.content))


def _coerce_item(layer: str, item: Any, index: int) -> ContextItem:
    if isinstance(item, ContextItem):
        return item
    if isinstance(item, Mapping):
        content = item.get("content", "")
        return ContextItem(
            id=str(item.get("id", f"{layer}-{index}")),
            content=content,
            key=bool(item.get("key", False)),
            tokens=item.get("tokens"),
        )
    return ContextItem(id=f"{layer}-{index}", content=item)


def _trim_layer_to_budget(
    layer: str,
    items: list[ContextItem],
    budget: int,
    *,
    only_non_key: bool,
) -> tuple[list[ContextItem], list[dict[str, Any]]]:
    trimmed: list[dict[str, Any]] = []
    kept = list(items)
    total = sum(item.tokens or 0 for item in kept)
    index = len(kept) - 1
    while total > budget and index >= 0:
        item = kept[index]
        if only_non_key and item.key:
            index -= 1
            continue
        kept.pop(index)
        total -= item.tokens or 0
        trimmed.append(
            {
                "layer": layer,
                "id": item.id,
                "tokens": item.tokens or 0,
                "reason": "layer_budget",
                "key": item.key,
            }
        )
        index = min(index - 1, len(kept) - 1)
    return kept, trimmed


def build_context(
    layers: Mapping[str, Sequence[Any]],
    budgets: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Apply the four-layer budget.

    Trimming order is history -> reference -> core non-key items. Feedback is
    injected in full and is never trimmed; over-budget feedback or key core
    items raise ContextBudgetError instead of silently dropping human input.
    """

    merged_budgets = dict(DEFAULT_BUDGETS)
    if budgets:
        for layer, value in budgets.items():
            if layer not in DEFAULT_BUDGETS:
                raise ContractError(
                    "INVALID_CONTEXT_BUDGET",
                    f"Unknown context layer: {layer}",
                    {"field": "budgets", "fix": f"Use layers {LAYER_ORDER}"},
                )
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ContractError(
                    "INVALID_CONTEXT_BUDGET",
                    f"Budget for {layer} must be a non-negative integer",
                    {"field": f"budgets.{layer}", "fix": "Use an integer >= 0"},
                )
            merged_budgets[layer] = value

    normalized: dict[str, list[ContextItem]] = {}
    for layer in LAYER_ORDER:
        raw_items = layers.get(layer, ()) if layers else ()
        if not isinstance(raw_items, Sequence) or isinstance(raw_items, (str, bytes)):
            raise ContractError(
                "INVALID_CONTEXT_LAYER",
                f"Context layer {layer} must be a sequence of items",
                {"field": f"layers.{layer}", "fix": "Pass a list of context items"},
            )
        normalized[layer] = [
            _coerce_item(layer, item, index)
            for index, item in enumerate(raw_items)
        ]

    trimmed: list[dict[str, Any]] = []
    for layer in TRIM_ORDER:
        kept, removed = _trim_layer_to_budget(
            layer,
            normalized[layer],
            merged_budgets[layer],
            only_non_key=False,
        )
        normalized[layer] = kept
        trimmed.extend(removed)

    feedback_tokens = sum(item.tokens or 0 for item in normalized["feedback"])
    if feedback_tokens > merged_budgets["feedback"]:
        raise ContextBudgetError(
            "CONTEXT_BUDGET_EXCEEDED",
            "feedback layer exceeds budget and cannot be trimmed",
            {
                "layer": "feedback",
                "tokens": feedback_tokens,
                "budget": merged_budgets["feedback"],
                "fix": "Shorten feedback directives or raise the feedback budget",
            },
        )

    core_kept, core_removed = _trim_layer_to_budget(
        "core",
        normalized["core"],
        merged_budgets["core"],
        only_non_key=True,
    )
    normalized["core"] = core_kept
    trimmed.extend(core_removed)
    core_tokens = sum(item.tokens or 0 for item in normalized["core"])
    if core_tokens > merged_budgets["core"]:
        raise ContextBudgetError(
            "CORE_CONTEXT_OVER_BUDGET",
            "core context exceeds budget even after trimming non-key items",
            {
                "layer": "core",
                "tokens": core_tokens,
                "budget": merged_budgets["core"],
                "fix": "Reduce key core inputs or raise the core budget",
            },
        )

    rendered_layers: dict[str, list[dict[str, Any]]] = {}
    tokens_by_layer: dict[str, int] = {}
    for layer in LAYER_ORDER:
        items = normalized[layer]
        rendered_layers[layer] = [
            {
                "id": item.id,
                "content": item.content,
                "key": item.key,
                "tokens": item.tokens or 0,
            }
            for item in items
        ]
        tokens_by_layer[layer] = sum(item.tokens or 0 for item in items)

    digest_material = {
        layer: [
            {"id": item.id, "content": item.content, "key": item.key}
            for item in normalized[layer]
        ]
        for layer in LAYER_ORDER
    }
    return {
        "schema_version": "1.0",
        "layers": rendered_layers,
        "budgets": merged_budgets,
        "tokens_by_layer": tokens_by_layer,
        "total_tokens": sum(tokens_by_layer.values()),
        "trimmed": trimmed,
        "digest": sha256_json(digest_material),
    }


def render_context_text(package: Mapping[str, Any]) -> str:
    """Render a context package into a deterministic text block for a prompt."""

    sections: list[str] = []
    for layer in ("feedback", "core", "reference", "history"):
        items = package.get("layers", {}).get(layer, [])
        if not items:
            continue
        sections.append(f"[{layer}]")
        for item in items:
            content = item["content"]
            if not isinstance(content, str):
                content = json.dumps(content, ensure_ascii=False, sort_keys=True)
            sections.append(f"- {item['id']}: {content}")
    return "\n".join(sections)
