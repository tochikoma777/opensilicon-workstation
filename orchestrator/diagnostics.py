"""Error diagnosis engine (L1/L2/L3) with noise-aware conclusions."""

from __future__ import annotations

from typing import Any, Mapping, Sequence
from uuid import uuid4

from orchestrator.contracts.common import ContractError
from orchestrator.noise import evaluate_criterion

MAX_LOG_TAIL = 50
KNOWN_DIRECTIONS = {
    "wns_ns": "higher_is_better",
    "tns_ns": "higher_is_better",
    "coverage_line": "higher_is_better",
    "area_um2": "lower_is_better",
    "power_proxy_mw": "lower_is_better",
    "wire_length_um": "lower_is_better",
    "drc_violations": "lower_is_better",
}

STAGE_RULES: dict[str, dict[str, Any]] = {
    "S2": {
        "category": "lint_error",
        "level": "L1",
        "summary": "RTL lint 未通过",
        "causes": [
            {"cause": "位宽/未使用信号/锁存器推断", "probability": 0.6},
            {"cause": "语法错误或模块接口不匹配", "probability": 0.4},
        ],
        "steps": [
            "打开失败日志的错误锚点，确认首条 error 的文件与行号",
            "对照规格检查接口位宽与复位/时钟约束",
            "修复后仅重跑 S2，并确认下游 STALE 影响范围",
        ],
    },
    "S9": {
        "category": "route_violation",
        "level": "L1",
        "summary": "布线阶段违例",
        "causes": [
            {"cause": "布线拥塞/overflow 超限", "probability": 0.6},
            {"cause": "时序约束过紧或 floorplan 不合理", "probability": 0.4},
        ],
        "steps": [
            "查看 S9 overflow 报告与拥塞区域坐标",
            "确认差异是否在实测噪声阈值 T 之外",
            "按允许回边 S9→S5 修改 SDC 或约束例外后重跑",
        ],
    },
    "S10": {
        "category": "sta_violation",
        "level": "L1",
        "summary": "STA 时序未收敛",
        "causes": [
            {"cause": "关键路径 setup/hold 违例", "probability": 0.6},
            {"cause": "时钟约束/例外缺失或过紧", "probability": 0.4},
        ],
        "steps": [
            "打开 Top-N 违例路径，定位起点/终点与 corner",
            "对照 NoiseProfile 判定差异是否在 T 内（噪声内不判回归）",
            "在 T 外时走允许回边 S10/S11→S6，预算内按人工确认流程处理",
        ],
    },
    "S11": {
        "category": "drc_violation",
        "level": "L1",
        "summary": "DRC 签核未通过",
        "causes": [
            {"cause": "金属/过孔间距或宽度规则违例", "probability": 0.6},
            {"cause": "floorplan/PDN 或局部 RTL 约束不满足", "probability": 0.4},
        ],
        "steps": [
            "在版图屏定位 DRC 违例坐标与规则名",
            "检查是否存在已批准的 Waiver（WAIVED 不得显示为全绿）",
            "需要 RTL 修改时必须人工确认后回边 S10/S11→S6",
        ],
    },
    "S12": {
        "category": "lvs_mismatch",
        "level": "L1",
        "summary": "LVS 未唯一匹配",
        "causes": [
            {"cause": "版图与网表连接性不一致", "probability": 0.7},
            {"cause": "端口/电源地网络标注缺失", "probability": 0.3},
        ],
        "steps": [
            "查看 Netgen/KLayout 双跑报告并定位不匹配模块",
            "核对端口列表与网表实例连接",
            "不得用 GDS sha256 或 XOR 通过替代 LVS",
        ],
    },
}


def _normalize_metrics(
    metrics: Any, noise_profile: Mapping[str, Any] | None
) -> list[dict[str, Any]]:
    if metrics is None:
        return []
    items = metrics.items() if isinstance(metrics, Mapping) else metrics
    results: list[dict[str, Any]] = []
    for item in items:
        if isinstance(metrics, Mapping):
            name, raw = item
            if isinstance(raw, Mapping):
                entry = {"metric": name, **raw}
            else:
                entry = {"metric": name, "current": raw}
        else:
            if not isinstance(item, Mapping):
                continue
            entry = dict(item)
        name = entry.get("metric")
        if not isinstance(name, str) or not name:
            continue
        baseline = entry.get("baseline")
        current = entry.get("current")
        threshold = entry.get("threshold")
        direction = entry.get("direction") or KNOWN_DIRECTIONS.get(
            name, "higher_is_better"
        )
        evaluated = evaluate_criterion(
            metric=name,
            baseline=baseline,
            current=current,
            threshold=threshold,
            direction=direction,
            profile=noise_profile,
            waived=bool(entry.get("waived", False)),
            error=entry.get("error"),
        )
        results.append(evaluated)
    return results


def _noise_conclusion(
    criteria: Sequence[Mapping[str, Any]],
    noise_profile: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    if not criteria:
        return None
    within = [item for item in criteria if item.get("result") == "within_noise"]
    uncalibrated = [
        item for item in criteria if item.get("result") == "unevaluated"
    ]
    outside = [
        item
        for item in criteria
        if item.get("class") in ("clear", "detectable")
    ]
    if within:
        t_delete = next(
            (item.get("noise_T") for item in within if item.get("noise_T")), None
        )
        return {
            "within_noise": True,
            "conclusion": "差异在噪声阈值内，不构成回归",
            "primary_summary": "差异在噪声阈值内，不构成回归",
            "T_source": {
                "design_id": (noise_profile or {}).get("design_id"),
                "pdk_id": (noise_profile or {}).get("pdk_id"),
                "method": (noise_profile or {}).get("method"),
                "n_runs": (noise_profile or {}).get("n_runs"),
                "seed_set_ref": (t_delete or {}).get("seed_set_ref"),
                "T_low": (t_delete or {}).get("T_low"),
                "T_high": (t_delete or {}).get("T_high"),
            },
            "criteria": [
                {
                    "metric": item.get("metric"),
                    "result": item.get("result"),
                    "class": item.get("class"),
                    "delta": item.get("delta"),
                    "noise_T": item.get("noise_T"),
                }
                for item in criteria
            ],
        }
    if uncalibrated or not noise_profile or not noise_profile.get("calibrated"):
        return {
            "within_noise": False,
            "conclusion": "T 未标定，差异判为 unevaluated；禁止展示优于/劣于",
            "primary_summary": "NoiseProfile 未标定，无法判定指标退化是否属于噪声",
            "T_source": {
                "calibrated": False,
                "design_id": (noise_profile or {}).get("design_id"),
                "pdk_id": (noise_profile or {}).get("pdk_id"),
                "method": (noise_profile or {}).get("method"),
                "n_runs": (noise_profile or {}).get("n_runs"),
            },
            "criteria": [
                {
                    "metric": item.get("metric"),
                    "result": item.get("result"),
                    "class": item.get("class"),
                    "delta": item.get("delta"),
                    "noise_T": item.get("noise_T"),
                }
                for item in criteria
            ],
        }
    if outside:
        return {
            "within_noise": False,
            "conclusion": "差异在实测噪声阈值 T 之外，按真实违例/回归处理",
            "primary_summary": "指标差异在实测噪声阈值 T 之外",
            "T_source": {
                "calibrated": True,
                "design_id": noise_profile.get("design_id"),
                "pdk_id": noise_profile.get("pdk_id"),
                "method": noise_profile.get("method"),
                "n_runs": noise_profile.get("n_runs"),
            },
            "criteria": [
                {
                    "metric": item.get("metric"),
                    "result": item.get("result"),
                    "class": item.get("class"),
                    "delta": item.get("delta"),
                    "noise_T": item.get("noise_T"),
                }
                for item in criteria
            ],
        }
    return None


def _suggested_actions(
    *, stage: str, level: str, error: str, category: str
) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    lower = error.lower()
    if "budget exhausted" in lower:
        actions.append(
            {
                "id": "manual_takeover",
                "label": "人工接管 FixLoop 并确认下一步",
                "action": "open_review",
                "requires_confirmation": True,
            }
        )
    if stage == "S10":
        actions.extend(
            [
                {
                    "id": "rerun_relaxed_constraint",
                    "label": "放宽约束重跑 S10",
                    "action": "rerun_stage",
                    "params": {"stage": "S10", "mode": "relax_constraint"},
                    "requires_confirmation": True,
                },
                {
                    "id": "request_floorplan_back_edge",
                    "label": "申请 S10/S11→S6 回边",
                    "action": "request_back_edge",
                    "params": {"from_node": "S10", "to_node": "S6"},
                    "requires_confirmation": True,
                },
            ]
        )
    if stage == "S11":
        actions.append(
            {
                "id": "request_floorplan_back_edge",
                "label": "申请 S11→S6 回边（RTL 修改需人工确认）",
                "action": "request_back_edge",
                "params": {"from_node": "S11", "to_node": "S6"},
                "requires_confirmation": True,
            }
        )
    if category == "noise_within_threshold":
        actions.insert(
            0,
            {
                "id": "no_fix_within_noise",
                "label": "不修复，差异在噪声阈值内",
                "action": "dismiss",
                "requires_confirmation": True,
            },
        )
    if level == "L3":
        actions.append(
            {
                "id": "ai_fix_suggestion",
                "label": "启动 AI 修复建议（需二次确认，仅生成建议）",
                "action": "request_ai_fix_suggestion",
                "requires_confirmation": True,
            }
        )
    if not actions:
        actions.append(
            {
                "id": "rerun_stage",
                "label": f"确认后重跑 {stage}",
                "action": "rerun_stage",
                "params": {"stage": stage},
                "requires_confirmation": True,
            }
        )
    return actions


def diagnose_failure(
    *,
    stage: str,
    error: str,
    logs: Sequence[Any] | None = None,
    metrics: Any = None,
    noise_profile: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a deterministic Diagnosis from a stage failure.

    Every suggested action requires explicit confirmation. If metric changes are
    within measured noise T, the primary conclusion is "no regression".
    """
    if not isinstance(stage, str) or not stage:
        raise ContractError(
            "INVALID_DIAGNOSIS",
            "Diagnosis requires a stage",
            {"field": "stage", "fix": "Provide the failed stage node_id"},
        )
    error_text = str(error or "").strip() or "stage failed without error message"
    rule = STAGE_RULES.get(stage)
    level = "L2"
    category = f"stage_failure_{stage.lower()}"
    summary = f"{stage} 执行失败"
    causes = [
        {"cause": "工具执行返回非零或产物校验失败", "probability": 0.6},
        {"cause": "输入/约束与环境不满足该阶段前置条件", "probability": 0.4},
    ]
    steps = [
        "打开日志尾部的错误锚点，确认首条 error 与退出码",
        "核对输入产物与 manifest 环境快照是否漂移",
        "修复后重跑当前阶段并检查下游 STALE 影响范围",
    ]
    if "budget exhausted" in error_text.lower():
        level = "L1"
        category = "fix_loop_budget_exhausted"
        summary = "FixLoop 预算耗尽，需要人工接管"
        causes = [
            {"cause": "自动 + 人工修复轮次已用尽", "probability": 0.8},
            {"cause": "违例持续存在或修复未命中根因", "probability": 0.2},
        ]
        steps = [
            "查看 FixLoop 迭代时间线与每轮差异相对噪声 T 的位置",
            "确认是否仍属同一违例类别并达到人工接管条件",
            "人工决定继续修复或调整方案；不得放宽噪声纪律",
        ]
    elif rule is not None:
        level = rule["level"]
        category = rule["category"]
        summary = rule["summary"]
        causes = list(rule["causes"])
        steps = list(rule["steps"])
    else:
        # L3: unknown/unclassified errors escalate to human + AI suggestion
        if not stage.startswith("S") or not error_text:
            level = "L3"
            category = "unknown_error"
            summary = f"{stage} 未知错误，需人工或 AI 辅助定位"
            causes = [
                {"cause": "错误未被现有模式库覆盖", "probability": 0.7},
                {"cause": "外部工具/环境异常", "probability": 0.3},
            ]
            steps = [
                "收集失败上下文、日志尾部与环境快照",
                "请求 AI 修复建议（仅建议，执行需二次确认）",
                "人工确认根因后记录到经验库与诊断模式库",
            ]
        elif any(
            marker in error_text.lower()
            for marker in ("stderr", "exception", "timeout", "exit code")
        ):
            level = "L2"
            category = "generic_tool_error"
            summary = f"{stage} 工具错误，需按阶段规则排查"
        else:
            level = "L3"
            category = "unknown_error"
            summary = f"{stage} 未知错误，需人工或 AI 辅助定位"
            causes = [
                {"cause": "错误未被现有模式库覆盖", "probability": 0.7},
                {"cause": "外部工具/环境异常", "probability": 0.3},
            ]
            steps = [
                "收集失败上下文、日志尾部与环境快照",
                "请求 AI 修复建议（仅建议，执行需二次确认）",
                "人工确认根因后记录到经验库与诊断模式库",
            ]
    criteria = _normalize_metrics(metrics, noise_profile)
    noise_context = _noise_conclusion(criteria, noise_profile)
    if noise_context and noise_context["within_noise"]:
        level = "L1"
        category = "noise_within_threshold"
        summary = noise_context["primary_summary"]
    elif noise_context:
        summary = noise_context["primary_summary"]
    log_entries = []
    for item in list(logs or [])[-MAX_LOG_TAIL:]:
        if isinstance(item, Mapping):
            log_entries.append(
                {
                    "message": str(item.get("message", item.get("event_type", ""))),
                    "level": item.get("level", "info"),
                    "node_id": item.get("node_id"),
                    "run_seq": item.get("run_seq"),
                }
            )
        else:
            log_entries.append({"message": str(item), "level": "info"})
    return {
        "diagnosis_id": f"diag-{uuid4().hex[:12]}",
        "stage": stage,
        "level": level,
        "category": category,
        "summary": summary,
        "error": error_text,
        "causes": sorted(causes, key=lambda item: item["probability"], reverse=True),
        "steps": steps,
        "suggested_actions": _suggested_actions(
            stage=stage, level=level, error=error_text, category=category
        ),
        "log_tail": log_entries,
        "log_tail_limit": MAX_LOG_TAIL,
        "noise_context": noise_context,
        "criteria": criteria,
        "hard_acceptance": False,
    }
