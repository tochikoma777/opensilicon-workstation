"""NoiseProfile validation and six-state Criterion evaluation.

T is only usable when a NoiseProfile was explicitly recorded from at least
eleven paired runs. Without a calibrated profile every comparison stays
``unevaluated`` and no better/worse statement is allowed.
"""

from __future__ import annotations

from typing import Any, Mapping

from orchestrator.contracts.common import ContractError

CRITERION_RESULTS = (
    "pass",
    "fail",
    "within_noise",
    "waived",
    "unevaluated",
    "error",
)
NOISE_CLASSES = ("clear", "detectable", "noise")
REQUIRED_PAIRED_RUNS = 11


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractError(
            "INVALID_NOISE_VALUE",
            f"{field} must be a number",
            {"field": field, "fix": "Provide a finite numeric value"},
        )
    return float(value)


def validate_noise_profile(profile: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(profile, Mapping):
        raise ContractError(
            "INVALID_NOISE_PROFILE",
            "noise_profile must be an object",
            {"field": "noise_profile", "fix": "Provide a NoiseProfile object"},
        )
    for key in ("design_id", "pdk_id", "method"):
        value = profile.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ContractError(
                "INVALID_NOISE_PROFILE",
                f"NoiseProfile requires a non-empty {key}",
                {"field": f"noise_profile.{key}", "fix": f"Provide {key}"},
            )
    n_runs = profile.get("n_runs")
    if isinstance(n_runs, bool) or not isinstance(n_runs, int) or n_runs < 0:
        raise ContractError(
            "INVALID_NOISE_PROFILE",
            "NoiseProfile n_runs must be a non-negative integer",
            {"field": "noise_profile.n_runs", "fix": "Count paired runs"},
        )
    calibrated = profile.get("calibrated")
    if not isinstance(calibrated, bool):
        raise ContractError(
            "INVALID_NOISE_PROFILE",
            "NoiseProfile calibrated must be a boolean",
            {"field": "noise_profile.calibrated", "fix": "Set calibrated true/false"},
        )
    raw_profiles = profile.get("profiles")
    if not isinstance(raw_profiles, list):
        raise ContractError(
            "INVALID_NOISE_PROFILE",
            "NoiseProfile profiles must be a list",
            {"field": "noise_profile.profiles", "fix": "Provide metric thresholds"},
        )
    seen: set[str] = set()
    profiles: list[dict[str, Any]] = []
    for index, item in enumerate(raw_profiles):
        if not isinstance(item, Mapping):
            raise ContractError(
                "INVALID_NOISE_PROFILE",
                "NoiseProfile metric entry must be an object",
                {"field": f"noise_profile.profiles[{index}]", "fix": "Use an object"},
            )
        metric = item.get("metric")
        if not isinstance(metric, str) or not metric.strip():
            raise ContractError(
                "INVALID_NOISE_PROFILE",
                "NoiseProfile metric name is required",
                {"field": f"noise_profile.profiles[{index}].metric", "fix": "Name the metric"},
            )
        if metric in seen:
            raise ContractError(
                "DUPLICATE_NOISE_METRIC",
                f"NoiseProfile repeats metric: {metric}",
                {"field": f"noise_profile.profiles[{index}].metric", "fix": "List each metric once"},
            )
        seen.add(metric)
        t_low = _number(
            item.get("T_low"), f"noise_profile.profiles[{index}].T_low"
        )
        t_high = _number(
            item.get("T_high"), f"noise_profile.profiles[{index}].T_high"
        )
        if t_low > t_high:
            raise ContractError(
                "INVALID_NOISE_INTERVAL",
                "NoiseProfile has T_low greater than T_high",
                {"field": f"noise_profile.profiles[{index}]", "fix": "Order the interval"},
            )
        seed_set_ref = item.get("seed_set_ref")
        if not isinstance(seed_set_ref, str) or not seed_set_ref.strip():
            raise ContractError(
                "INVALID_NOISE_PROFILE",
                "NoiseProfile metric entry requires seed_set_ref",
                {"field": f"noise_profile.profiles[{index}].seed_set_ref", "fix": "Reference seed set"},
            )
        entry: dict[str, Any] = {
            "metric": metric,
            "T_low": t_low,
            "T_high": t_high,
            "seed_set_ref": seed_set_ref,
        }
        if "n_runs" in item:
            entry["n_runs"] = item["n_runs"]
        profiles.append(entry)
    if calibrated and (n_runs < REQUIRED_PAIRED_RUNS or not profiles):
        raise ContractError(
            "NOISE_NOT_CALIBRATED",
            "Calibrated NoiseProfile requires >=11 paired runs and metric profiles",
            {
                "field": "noise_profile",
                "n_runs": n_runs,
                "fix": "Calibrate T from at least 11 paired runs or mark calibrated=false",
            },
        )
    normalized: dict[str, Any] = {
        "design_id": profile["design_id"],
        "pdk_id": profile["pdk_id"],
        "method": profile["method"],
        "n_runs": n_runs,
        "calibrated": calibrated,
        "profiles": profiles,
    }
    for optional in ("recorded_at", "run_id", "source_ref", "boundary"):
        if optional in profile:
            normalized[optional] = profile[optional]
    return normalized


def profile_for_metric(
    profile: Mapping[str, Any] | None, metric: str
) -> dict[str, Any] | None:
    if not isinstance(profile, Mapping) or not profile.get("calibrated"):
        return None
    for item in profile.get("profiles", []):
        if isinstance(item, Mapping) and item.get("metric") == metric:
            return dict(item)
    return None


def classify_delta(
    delta: float, metric_profile: Mapping[str, Any] | None
) -> tuple[str, dict[str, Any] | None]:
    """Return (class, noise_ref); class is clear/detectable/noise or unevaluated."""
    if metric_profile is None:
        return "unevaluated", None
    t_low = float(metric_profile["T_low"])
    t_high = float(metric_profile["T_high"])
    noise_T = {
        "T_low": t_low,
        "T_high": t_high,
        "seed_set_ref": metric_profile.get("seed_set_ref"),
    }
    if t_low <= delta <= t_high:
        return "noise", noise_T
    return "clear", noise_T


def _threshold_passed(value: float, threshold: float, direction: str) -> bool:
    if direction == "higher_is_better":
        return value >= threshold
    if direction == "lower_is_better":
        return value <= threshold
    raise ContractError(
        "INVALID_DIRECTION",
        f"Unknown metric direction: {direction}",
        {"field": "direction", "fix": "Use higher_is_better or lower_is_better"},
    )


def evaluate_criterion(
    *,
    metric: str,
    baseline: float | None = None,
    current: float | None = None,
    threshold: float | None = None,
    direction: str = "higher_is_better",
    profile: Mapping[str, Any] | None = None,
    waived: bool = False,
    error: str | None = None,
) -> dict[str, Any]:
    """Evaluate one Criterion using the six-state model.

    Comparisons against a baseline require a calibrated NoiseProfile; otherwise
    the result is ``unevaluated`` and ``comparison_allowed`` is false.
    """
    if error:
        return {
            "metric": metric,
            "result": "error",
            "class": "unevaluated",
            "comparison_allowed": False,
            "display_verdict": "error",
            "reason": error,
        }
    if waived:
        return {
            "metric": metric,
            "result": "waived",
            "class": "unevaluated",
            "comparison_allowed": False,
            "display_verdict": "waived",
            "reason": "waived by approved waiver",
        }
    if baseline is None and current is None and threshold is None:
        return {
            "metric": metric,
            "result": "unevaluated",
            "class": "unevaluated",
            "comparison_allowed": False,
            "display_verdict": "unevaluated",
            "reason": "no measurement or threshold supplied",
        }
    if threshold is not None:
        if current is None:
            return {
                "metric": metric,
                "result": "unevaluated",
                "class": "unevaluated",
                "comparison_allowed": False,
                "display_verdict": "unevaluated",
                "reason": "current measurement missing",
            }
        passed = _threshold_passed(current, threshold, direction)
        if baseline is None:
            return {
                "metric": metric,
                "result": "pass" if passed else "fail",
                "class": "unevaluated",
                "comparison_allowed": False,
                "display_verdict": "unevaluated",
                "threshold": threshold,
                "direction": direction,
                "current": current,
                "reason": "threshold-only criterion does not use noise comparison",
            }
    if baseline is None or current is None:
        return {
            "metric": metric,
            "result": "unevaluated",
            "class": "unevaluated",
            "comparison_allowed": False,
            "display_verdict": "unevaluated",
            "reason": "comparison requires baseline and current measurements",
        }
    metric_profile = profile_for_metric(profile, metric)
    if metric_profile is None:
        reason = (
            "no calibrated NoiseProfile recorded"
            if not profile or not profile.get("calibrated")
            else f"metric {metric} absent from NoiseProfile"
        )
        return {
            "metric": metric,
            "result": "unevaluated",
            "class": "unevaluated",
            "comparison_allowed": False,
            "display_verdict": "unevaluated",
            "baseline": baseline,
            "current": current,
            "delta": current - baseline,
            "noise_T": None,
            "reason": reason,
        }
    delta = current - baseline
    klass, noise_T = classify_delta(delta, metric_profile)
    if klass == "noise":
        return {
            "metric": metric,
            "result": "within_noise",
            "class": "noise",
            "comparison_allowed": False,
            "display_verdict": "noise",
            "baseline": baseline,
            "current": current,
            "delta": delta,
            "noise_T": noise_T,
            "reason": "|delta| within measured noise threshold T; no better/worse claim",
        }
    if direction == "higher_is_better":
        improved = delta > 0
    else:
        improved = delta < 0
    result = "pass" if improved else "fail"
    if threshold is not None:
        result = "pass" if _threshold_passed(current, threshold, direction) else "fail"
    return {
        "metric": metric,
        "result": result,
        "class": klass,
        "comparison_allowed": True,
        "display_verdict": "improved" if improved else "degraded",
        "baseline": baseline,
        "current": current,
        "delta": delta,
        "noise_T": noise_T,
        "threshold": threshold,
        "direction": direction,
    }


def noise_suppression_required(criterion: Mapping[str, Any]) -> bool:
    """True when a criterion cannot justify an automatic back edge."""
    return criterion.get("result") in ("within_noise", "unevaluated", "error", "waived")
