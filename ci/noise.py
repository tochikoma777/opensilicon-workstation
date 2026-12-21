"""Minimal M0 noise-spread script; it never adopts T or passes V3."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

CALIBRATION_METRICS = (
    "effective_clock_period_ns",
    "wns_ns",
    "area_um2",
    "power_proxy_mw",
    "wire_length_um",
)
REQUIRED_PAIRED_RUNS = 11


def _metrics_mapping(run: Mapping[str, Any]) -> Mapping[str, Any]:
    if isinstance(run.get("metrics"), Mapping):
        return run["metrics"]
    return run


def _metric_value(metrics: Mapping[str, Any], name: str) -> float | None:
    value = metrics.get(name)
    if isinstance(value, Mapping) and "value" in value:
        value = value["value"]
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def calibrate_noise(
    runs: Sequence[Mapping[str, Any]],
    *,
    design_id: str,
    pdk_id: str,
    seed_set_ref: str = "paired-reference",
) -> dict[str, Any]:
    count = len(runs)
    result: dict[str, Any] = {
        "design_id": design_id,
        "pdk_id": pdk_id,
        "n_runs": count,
        "required_runs": REQUIRED_PAIRED_RUNS,
        "t_calibrated": False,
        "adopted": False,
        "v3": "not_evaluated",
        "status": "uncalibrated",
        "profile_candidate": None,
        "reason": (
            "M0 only runs the minimal noise script; O8 defers noise calibration/adoption to M2, "
            "so T is not declared calibrated and V3 is not passed"
        ),
    }
    if count < REQUIRED_PAIRED_RUNS:
        result["reason"] = (
            f"{count} paired runs < {REQUIRED_PAIRED_RUNS}; T remains uncalibrated and V3 is not passed"
        )
        return result
    profiles: list[dict[str, Any]] = []
    for metric in CALIBRATION_METRICS:
        values = [
            value
            for run in runs
            if (value := _metric_value(_metrics_mapping(run), metric)) is not None
        ]
        if len(values) != count:
            continue
        profiles.append(
            {
                "metric": metric,
                "T_low": min(values),
                "T_high": max(values),
                "n_runs": count,
                "seed_set_ref": seed_set_ref,
                "status": "candidate_only",
            }
        )
    result["status"] = "candidate_only"
    result["profile_candidate"] = {
        "method": f"paired>={REQUIRED_PAIRED_RUNS}",
        "n_runs": count,
        "profiles": profiles,
    }
    return result


def calibrate_noise_profile(
    runs: Sequence[Mapping[str, Any]],
    *,
    design_id: str,
    pdk_id: str,
    seed_set_ref: str = "paired-reference",
) -> dict[str, Any]:
    """Build a NoiseProfile from >=11 paired runs (D4 method, no fixed tolerance).

    Thresholds are measured deltas relative to the first (baseline) run as an
    interval [T_low, T_high]. Fewer than 11 runs return an uncalibrated profile.
    """
    count = len(runs)
    if count < REQUIRED_PAIRED_RUNS:
        return {
            "design_id": design_id,
            "pdk_id": pdk_id,
            "method": f"paired>={REQUIRED_PAIRED_RUNS}",
            "n_runs": count,
            "calibrated": False,
            "profiles": [],
            "reason": (
                f"{count} paired runs < {REQUIRED_PAIRED_RUNS}; "
                "T remains uncalibrated and V3 is not passed"
            ),
        }
    profiles: list[dict[str, Any]] = []
    for metric in CALIBRATION_METRICS:
        values = [
            value
            for run in runs
            if (value := _metric_value(_metrics_mapping(run), metric)) is not None
        ]
        if len(values) != count:
            continue
        baseline = values[0]
        deltas = [value - baseline for value in values]
        profiles.append(
            {
                "metric": metric,
                "T_low": min(deltas),
                "T_high": max(deltas),
                "n_runs": count,
                "seed_set_ref": seed_set_ref,
                "status": "calibrated",
            }
        )
    if not profiles:
        return {
            "design_id": design_id,
            "pdk_id": pdk_id,
            "method": f"paired>={REQUIRED_PAIRED_RUNS}",
            "n_runs": count,
            "calibrated": False,
            "profiles": [],
            "reason": "no complete calibration metric across all paired runs",
        }
    return {
        "design_id": design_id,
        "pdk_id": pdk_id,
        "method": f"paired>={REQUIRED_PAIRED_RUNS}",
        "n_runs": count,
        "calibrated": True,
        "profiles": profiles,
    }
