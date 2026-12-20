"""Input mapping matrix and S0/S1 mode selection for M1."""

from __future__ import annotations

from typing import Any, Mapping

from orchestrator.contracts.common import ContractError

INPUT_MAPPING_SCHEMA_VERSION = "1.0"
VALID_S0_MODES = frozenset(
    {"generate", "validate", "validate_degraded", "extract_minimal", "SKIPPED"}
)
VALID_S1_MODES = frozenset({"rtl_gen", "review", "SKIPPED"})


def _require_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ContractError(
            "INVALID_INPUT_MAPPING",
            f"{field} must be a boolean",
            {"field": field, "fix": "Pass true or false"},
        )
    return value


def _skip_reason(reason: str | None, node_id: str) -> str:
    if not isinstance(reason, str) or not reason.strip():
        raise ContractError(
            "MISSING_SKIP_REASON",
            f"Explicitly skipping {node_id} requires a reason",
            {
                "field": f"skip_{node_id.lower()}_reason",
                "fix": "Provide a non-empty reason so SKIPPED is auditable",
            },
        )
    return reason.strip()


def build_input_mapping(
    *,
    has_requirement: bool,
    has_spec: bool,
    has_rtl: bool,
    skip_s0: bool = False,
    skip_s1: bool = False,
    skip_s0_reason: str | None = None,
    skip_s1_reason: str | None = None,
) -> dict[str, Any]:
    """Select S0/S1 modes from provided inputs (FR-A7 input matrix).

    User source material is never rewritten: validate modes expose the original
    text as ``user_source_readonly=True`` and keep structured parsing separate.
    """

    req = _require_bool(has_requirement, "has_requirement")
    spec = _require_bool(has_spec, "has_spec")
    rtl = _require_bool(has_rtl, "has_rtl")
    skip0 = _require_bool(skip_s0, "skip_s0")
    skip1 = _require_bool(skip_s1, "skip_s1")

    warnings: list[str] = []
    skipped_nodes: list[dict[str, str]] = []
    skip_reasons: dict[str, str] = {}

    if not (req or spec or rtl or skip0 or skip1):
        raise ContractError(
            "NO_INPUT",
            "At least one of requirement, spec, RTL, or an explicit skip is required",
            {
                "field": "inputs",
                "fix": "Provide requirement/spec/RTL input or explicitly skip S0/S1",
            },
        )

    if skip0:
        reason0 = _skip_reason(skip_s0_reason, "S0")
        s0_mode = "SKIPPED"
        skipped_nodes.append({"node_id": "S0", "reason": reason0})
        skip_reasons["S0"] = reason0
    elif req and spec:
        s0_mode = "validate"
    elif req and not spec:
        s0_mode = "generate"
    elif spec and not req:
        s0_mode = "validate_degraded"
        warnings.append(
            "缺少需求原文，无法做需求覆盖检查；仅做规格内部一致性与完备性审查"
        )
    else:
        # Only RTL was provided without requirement or spec.
        s0_mode = "extract_minimal"
        warnings.append(
            "仅提供 RTL：最小规格提取为推断草案（inferred），建议补充需求以提升后续 Agent 质量"
        )

    if skip1:
        reason1 = _skip_reason(skip_s1_reason, "S1")
        s1_mode = "SKIPPED"
        skipped_nodes.append({"node_id": "S1", "reason": reason1})
        skip_reasons["S1"] = reason1
    elif rtl:
        s1_mode = "review"
    else:
        s1_mode = "rtl_gen"

    if skip0 and skip1:
        start_node = "S2"
    elif skip0:
        start_node = "S1"
    else:
        start_node = "S0"

    path = f"S0({s0_mode}) → S1({s1_mode}) → S2 lint → … → S15 evidence"
    reasons: list[str] = []
    if s0_mode == "validate":
        reasons.append("已有需求与规格：validate 为推荐路径，输出一致性 diff 与追踪矩阵并强制过 G1")
    elif s0_mode == "validate_degraded":
        reasons.append("仅有规格：validate 降级为内部一致性与完备性审查")
    elif s0_mode == "generate":
        reasons.append("仅有需求或需求+参考 RTL：从需求生成规格")
    elif s0_mode == "extract_minimal":
        reasons.append("仅有 RTL：从 RTL 反推最小规格草案并标注推断")
    elif s0_mode == "SKIPPED":
        reasons.append("用户显式跳过 S0：SKIPPED 独立编码并写入原因")
    if s1_mode == "review":
        reasons.append("已有用户 RTL：S1 走审查模式，不改写用户代码")
    elif s1_mode == "rtl_gen":
        reasons.append("无用户 RTL：S1 生成 RTL")
    elif s1_mode == "SKIPPED":
        reasons.append("用户显式跳过 S1：SKIPPED 独立编码并写入原因")

    return {
        "schema_version": INPUT_MAPPING_SCHEMA_VERSION,
        "has_requirement": req,
        "has_spec": spec,
        "has_rtl": rtl,
        "s0_mode": s0_mode,
        "s1_mode": s1_mode,
        "start_node": start_node,
        "user_source_readonly": s0_mode in ("validate", "validate_degraded"),
        "validate_degraded": s0_mode == "validate_degraded",
        "skipped_nodes": skipped_nodes,
        "skip_reasons": skip_reasons,
        "warnings": warnings,
        "rationale": reasons,
        "path_preview": path,
    }


def validate_input_mapping_record(record: Mapping[str, Any]) -> None:
    """Validate an input_mapping record attached to RunRequested metadata."""

    if not isinstance(record, Mapping):
        raise ContractError(
            "INVALID_INPUT_MAPPING",
            "input_mapping must be an object",
            {"field": "input_mapping", "fix": "Provide a build_input_mapping() result"},
        )
    for field in ("has_requirement", "has_spec", "has_rtl"):
        _require_bool(record.get(field), f"input_mapping.{field}")
    if record.get("s0_mode") not in VALID_S0_MODES:
        raise ContractError(
            "INVALID_INPUT_MAPPING",
            f"Unsupported s0_mode: {record.get('s0_mode')!r}",
            {
                "field": "input_mapping.s0_mode",
                "fix": f"Use one of {sorted(VALID_S0_MODES)}",
            },
        )
    if record.get("s1_mode") not in VALID_S1_MODES:
        raise ContractError(
            "INVALID_INPUT_MAPPING",
            f"Unsupported s1_mode: {record.get('s1_mode')!r}",
            {
                "field": "input_mapping.s1_mode",
                "fix": f"Use one of {sorted(VALID_S1_MODES)}",
            },
        )
    if not isinstance(record.get("user_source_readonly"), bool):
        raise ContractError(
            "INVALID_INPUT_MAPPING",
            "input_mapping.user_source_readonly must be a boolean",
            {"field": "input_mapping.user_source_readonly", "fix": "Pass true or false"},
        )
    skipped = record.get("skipped_nodes")
    if not isinstance(skipped, list):
        raise ContractError(
            "INVALID_INPUT_MAPPING",
            "input_mapping.skipped_nodes must be a list",
            {"field": "input_mapping.skipped_nodes", "fix": "Use node/reason objects"},
        )
    for item in skipped:
        if (
            not isinstance(item, Mapping)
            or item.get("node_id") not in ("S0", "S1")
            or not isinstance(item.get("reason"), str)
            or not item["reason"].strip()
        ):
            raise ContractError(
                "INVALID_INPUT_MAPPING",
                "Each input_mapping.skipped_nodes item requires node_id S0/S1 and non-empty reason",
                {
                    "field": "input_mapping.skipped_nodes",
                    "fix": "Use {node_id: 'S0'|'S1', reason: '...'}",
                },
            )
