"""Dual-PDK comparison with per-PDK noise signoff and no cross-PDK ranking."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from adapters.pdk import PDKAdapter, load_pdk_adapter
from orchestrator.noise import evaluate_criterion, profile_for_metric
from orchestrator.contracts import ContractError

METRIC_DIRECTIONS = {
    "wns_ns": "higher_is_better",
    "tns_ns": "higher_is_better",
    "drc_violations": "lower_is_better",
    "area_um2": "lower_is_better",
    "instance_count": "lower_is_better",
    "power_proxy_mw": "lower_is_better",
    "wire_length_um": "lower_is_better",
    "coverage_pct": "higher_is_better",
}


def _metric_payload(raw: Mapping[str, Any], name: str) -> dict[str, Any]:
    value = raw.get(name)
    if isinstance(value, Mapping):
        entry = dict(value)
        value = entry.get("value")
    else:
        entry = {}
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return {"value": value, "threshold": entry.get("threshold"), "direction": entry.get("direction")}
    return {
        "value": value,
        "threshold": entry.get("threshold"),
        "direction": entry.get("direction") or METRIC_DIRECTIONS.get(name),
    }


def _adapter_for_run(run: Mapping[str, Any], pdk_root: Path | None = None) -> PDKAdapter:
    pdk_id = str(run.get("pdk_id") or run.get("pdk"))
    if not pdk_id:
        raise ContractError(
            "PDK_ID_REQUIRED",
            "Each run requires pdk_id for dual-PDK comparison",
            {"field": "runs[].pdk_id", "fix": "Record pdk_id on the run"},
        )
    return load_pdk_adapter(
        pdk_id,
        pdk_root=pdk_root,
    )


def compare_pdk_runs(
    runs: Sequence[Mapping[str, Any]],
    *,
    design_revision: str | None = None,
    rule_set: str | None = None,
    noise_profiles: Mapping[str, Mapping[str, Any]] | None = None,
    pdk_root: "Path | str | None" = None,
) -> dict[str, Any]:
    """Compare runs from different PDKs without cross-PDK better/worse claims.

    Each run dict carries run_id, pdk_id, metrics, optional pdk_digest,
    design_revision, rule_set, run_digest, baseline_metrics.
    """
    if len(runs) != 2:
        raise ContractError(
            "DUAL_PDK_REQUIRES_TWO_RUNS",
            "Dual-PDK comparison requires exactly two runs",
            {"field": "runs", "fix": "Provide two runs (one per PDK)"},
        )
    from pathlib import Path

    root = Path(pdk_root) if pdk_root else None
    adapters = [_adapter_for_run(run, root) for run in runs]
    design_values = [
        run.get("design_revision", design_revision) for run in runs
    ]
    rule_values = [run.get("rule_set", rule_set) for run in runs]
    comparability = adapters[0].can_compare(
        adapters[1],
        design_revision=design_values[0],
        other_design_revision=design_values[1],
        rule_set=rule_values[0],
        other_rule_set=rule_values[1],
        run_digests={
            "a": runs[0].get("run_digest"),
            "b": runs[1].get("run_digest"),
        },
    )
    if adapters[0].id == adapters[1].id:
        comparability["reasons"] = list(comparability["reasons"]) + [
            "both runs use the same PDK; dual-PDK comparison expects two distinct PDKs"
        ]
        comparability["comparable"] = False
    for label, run in zip(("a", "b"), runs):
        if not run.get("run_digest"):
            comparability["reasons"] = list(comparability["reasons"]) + [
                f"run_digest missing for run {label}"
            ]
            comparability["comparable"] = False
        if not (run.get("metrics") or {}):
            comparability["reasons"] = list(comparability["reasons"]) + [
                f"metrics missing for run {label}"
            ]
            comparability["comparable"] = False
    metric_names = sorted(
        {
            metric
            for run in runs
            for metric in (run.get("metrics") or {}).keys()
        }
    )
    profiles: dict[str, Mapping[str, Any] | None] = {}
    for index, adapter in enumerate(adapters):
        supplied = None
        if noise_profiles is not None:
            supplied = noise_profiles.get(adapter.id)
        if supplied is None:
            supplied = runs[index].get("noise_profile")
        profiles[adapter.id] = supplied
    metrics: list[dict[str, Any]] = []
    for metric in metric_names:
        per_pdk: list[dict[str, Any]] = []
        for index, adapter in enumerate(adapters):
            run = runs[index]
            raw_metrics = run.get("metrics") or {}
            payload = _metric_payload(raw_metrics, metric)
            baseline_metrics = run.get("baseline_metrics") or {}
            baseline = None
            if isinstance(baseline_metrics, Mapping) and metric in baseline_metrics:
                raw_baseline = baseline_metrics.get(metric)
                baseline = raw_baseline.get("value") if isinstance(raw_baseline, Mapping) else raw_baseline
            profile = profiles.get(adapter.id)
            criterion = evaluate_criterion(
                metric=metric,
                baseline=baseline if isinstance(baseline, (int, float)) else None,
                current=payload["value"] if isinstance(payload["value"], (int, float)) else None,
                threshold=payload["threshold"] if isinstance(payload["threshold"], (int, float)) else None,
                direction=payload["direction"] or "higher_is_better",
                profile=profile,
            )
            calibrated = bool(
                isinstance(profile, Mapping)
                and profile.get("calibrated")
                and profile_for_metric(profile, metric) is not None
            )
            per_pdk.append(
                {
                    "run_id": run.get("run_id"),
                    "pdk_id": adapter.id,
                    "pdk_digest": adapter.digest,
                    "value": payload["value"],
                    "unit": (raw_metrics.get(metric) or {}).get("unit")
                    if isinstance(raw_metrics.get(metric), Mapping)
                    else None,
                    "direction": payload["direction"],
                    "threshold": payload["threshold"],
                    "baseline": baseline,
                    "noise_profile_calibrated": calibrated,
                    "criterion_result": criterion.get("result"),
                    "noise_class": criterion.get("class"),
                    "signoff_result": criterion.get("result"),
                    "comparison_allowed": criterion.get("comparison_allowed"),
                    "display_verdict": criterion.get("display_verdict"),
                    "reason": criterion.get("reason"),
                }
            )
        cross_pdk = adapters[0].id != adapters[1].id
        metrics.append(
            {
                "metric": metric,
                "cross_pdk": cross_pdk,
                "ranked": False,
                "comparison_allowed": False if cross_pdk else comparability["better_worse_allowed"],
                "display_verdict": "not_ranked_cross_pdk" if cross_pdk else "per_pdk_signoff_only",
                "forbidden_verdicts": ["优于", "劣于", "improved", "degraded"] if cross_pdk else [],
                "per_pdk": per_pdk,
                "note": (
                    "跨 PDK 仅并排展示，按各 PDK 自身 NoiseProfile 与阈值签核；禁止跨 PDK 判定优劣"
                    if cross_pdk
                    else "同 PDK 才可按自身 NoiseProfile 判定优劣；T 未标定时为 unevaluated"
                ),
            }
        )
    return {
        "schema_version": "1.0",
        "kind": "dual_pdk_compare",
        "pdk_ids": [adapter.id for adapter in adapters],
        "comparability": comparability,
        "comparable": comparability["comparable"],
        "cross_pdk": comparability["cross_pdk"],
        "better_worse_allowed": comparability["better_worse_allowed"],
        "metrics": metrics,
        "per_pdk_signoff_required": True,
        "noise_profiles_present": {
            adapter.id: profiles.get(adapter.id) is not None for adapter in adapters
        },
        "boundaries": [
            "同一 RTL 在 SKY130A 与 IHP SG13G2 上并排展示指标与可比性键",
            "每个 PDK 必须各自按实测 NoiseProfile 签核，T 未标定不得声明通过比较项",
            "跨 PDK 不得输出优于/劣于结论",
        ],
    }
