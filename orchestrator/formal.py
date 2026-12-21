"""S2'/S5b formal checkpoints with independent SKIPPED/not_enabled encoding.

Formal tools are not adopted into the M2 main chain unless they satisfy D9
admission. Missing tools and skipped checkpoints must never be shown as pass.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

FORMAL_STAGES = ("S2'", "S5b")
FORMAL_TOOL_BOUNDARY = {
    "kepler-formal": {
        "decision": "not_adopted",
        "hard_acceptance": False,
        "reason": "未满足 D9 M 级准入（Nix/Cachix 分发与 compose 可用冲突），仅评估项",
    },
    "sby": {
        "admission": "not_installed",
        "hard_acceptance": False,
        "reason": "未获得 + 原因：本机未安装 SymbiYosys（启用需负责人另行授权）",
    },
    "yosys": {
        "admission": "not_installed",
        "hard_acceptance": False,
        "reason": "未获得 + 原因：本机未安装 Yosys（启用需负责人另行授权）",
    },
}


def _formal_result_from_events(
    events: Sequence[Mapping[str, Any]], node_id: str
) -> Mapping[str, Any] | None:
    latest = None
    for event in events:
        if event.get("type") != "StageExecutionResult":
            continue
        if event.get("node_id") != node_id:
            continue
        result = event.get("payload", {}).get("result")
        if isinstance(result, Mapping) and isinstance(result.get("formal"), Mapping):
            latest = result["formal"]
    return latest


def formal_layer_projection(events: Sequence[Mapping[str, Any]], state: Any) -> dict[str, Any]:
    checkpoints: dict[str, dict[str, Any]] = {}
    for node_id in FORMAL_STAGES:
        node = state.nodes[node_id]
        formal = _formal_result_from_events(events, node_id)
        stage_status = node.status.value
        formal_status: str
        reason: str
        if stage_status == "SKIPPED":
            formal_status = "SKIPPED"
            reason = node.stale_reason or "未获得 + 原因：未提供跳过原因"
        elif formal is not None:
            formal_status = str(
                formal.get("status")
                or formal.get("verdict")
                or ("inconclusive" if formal.get("inconclusive") else "not_enabled")
            )
            reason = str(
                formal.get("reason")
                or "formal result recorded by stage execution; L0/L1 kept separate"
            )
        elif stage_status in ("PENDING", "PROPOSED", "STALE"):
            formal_status = "not_enabled"
            reason = "形式层默认 not_enabled；仅在获得授权并满足准入后启用"
        elif stage_status == "RUNNING":
            formal_status = "running"
            reason = "形式检查运行中，结果未落盘前不显示通过"
        elif stage_status == "FAILED":
            formal_status = "failed"
            reason = node.last_error or "形式阶段失败"
        else:
            formal_status = "inconclusive"
            reason = "缺少形式结果证据，不得显示为通过"
        display_as_pass = formal_status in ("proved", "pass", "equiv_match") and not (
            isinstance(formal, Mapping) and formal.get("inconclusive")
        )
        if formal_status in ("SKIPPED", "not_enabled", "inconclusive"):
            display_as_pass = False
        checkpoints[node_id] = {
            "node_id": node_id,
            "stage_status": stage_status,
            "formal_status": formal_status,
            "reason": reason,
            "display_as_pass": display_as_pass,
            "independent_encoding": formal_status
            in ("SKIPPED", "not_enabled", "inconclusive"),
            "formal": dict(formal) if isinstance(formal, Mapping) else None,
        }
    return {
        "boundary": (
            "S2'/S5b 为可跳过检查点；SKIPPED/not_enabled/inconclusive 独立编码，"
            "均不得聚合为通过；未安装工具写「未获得 + 原因」"
        ),
        "hard_acceptance": False,
        "tools": {key: dict(value) for key, value in FORMAL_TOOL_BOUNDARY.items()},
        "checkpoints": checkpoints,
    }
