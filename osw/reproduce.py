"""R1-R4 and S0-S3 reproducibility assessment without overclaiming R4."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from adapters.librelane.parser import normalize_metrics
from orchestrator.contracts import ContractError, validate_evidence, validate_manifest
from osw.doctor import DoctorReport

R2_METRICS = ("area_um2", "wns_ns", "drc_violations")


def _flatten(value: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, item in value.items():
        full = f"{prefix}__{key}" if prefix else str(key)
        if isinstance(item, Mapping) and not set(item) <= {"value", "unit", "verdict"}:
            flat.update(_flatten(item, full))
        elif isinstance(item, Mapping) and "value" in item:
            flat[full] = item["value"]
        else:
            flat[full] = item
    return flat


def metric_snapshot(data: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(data, Mapping):
        return normalize_metrics({})
    source = data.get("metrics") if isinstance(data.get("metrics"), Mapping) else data
    return normalize_metrics(_flatten(source))


def evaluate_reproducibility(
    manifest: Mapping[str, Any],
    *,
    reproduced_manifest: Mapping[str, Any] | None = None,
    original_metrics: Mapping[str, Any] | None = None,
    reproduced_metrics: Mapping[str, Any] | None = None,
    doctor_report: DoctorReport | None = None,
    r3_profile: Mapping[str, Any] | None = None,
    r3_observations: Mapping[str, Sequence[float]] | None = None,
    byte_hashes: Sequence[str] | None = None,
    evidence: Mapping[str, Any] | None = None,
    has_events: bool = False,
    has_provenance: bool = False,
    externally_reproduced: bool = False,
) -> dict[str, Any]:
    r1 = _evaluate_r1(manifest, reproduced_manifest, doctor_report)
    r2 = _evaluate_r2(original_metrics, reproduced_metrics)
    r3 = _evaluate_r3(r3_profile, r3_observations)
    r4 = _evaluate_r4(byte_hashes)
    self_evidence = assess_self_evidence(
        evidence,
        has_events=has_events,
        has_provenance=has_provenance,
        r3=r3,
        externally_reproduced=externally_reproduced,
    )
    run_id = manifest.get("run_id") if isinstance(manifest, Mapping) else None
    return {
        "run_id": run_id,
        "r1": r1,
        "r2": r2,
        "r3": r3,
        "r4": r4,
        "self_evidence_level": self_evidence,
        "blocking": r1["status"] == "fail",
    }


def _evaluate_r1(
    manifest: Mapping[str, Any],
    reproduced_manifest: Mapping[str, Any] | None,
    doctor_report: DoctorReport | None,
) -> dict[str, Any]:
    try:
        validate_manifest(manifest)
    except ContractError as exc:
        return {
            "status": "fail",
            "reason": "manifest_digest/schema invalid",
            "error": exc.as_dict(),
        }
    if doctor_report is not None and doctor_report.blocked:
        failed = [check.name for check in doctor_report.checks if not check.ok]
        return {
            "status": "fail",
            "reason": "environment drift blocks reproducibility",
            "failed_checks": failed,
        }
    if reproduced_manifest is not None:
        try:
            validate_manifest(reproduced_manifest)
        except ContractError as exc:
            return {
                "status": "fail",
                "reason": "reproduced manifest invalid",
                "error": exc.as_dict(),
            }
        if reproduced_manifest["manifest_digest"] != manifest["manifest_digest"]:
            return {
                "status": "fail",
                "reason": "reproduced manifest_digest differs",
                "original": manifest["manifest_digest"],
                "reproduced": reproduced_manifest["manifest_digest"],
            }
    return {
        "status": "pass",
        "manifest_digest": manifest["manifest_digest"],
        "reason": "manifest snapshot digest verified",
    }


def _evaluate_r2(
    original_metrics: Mapping[str, Any] | None,
    reproduced_metrics: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if original_metrics is None or reproduced_metrics is None:
        return {
            "status": "unevaluated",
            "reason": "original or reproduced metrics not provided",
        }
    original = metric_snapshot(original_metrics)
    reproduced = metric_snapshot(reproduced_metrics)
    missing = [
        metric
        for metric in R2_METRICS
        if original.get(metric) is None or reproduced.get(metric) is None
    ]
    if missing:
        return {
            "status": "unevaluated",
            "reason": "required metrics missing",
            "missing": missing,
        }
    mismatches = {
        metric: {
            "original": original[metric],
            "reproduced": reproduced[metric],
        }
        for metric in R2_METRICS
        if original[metric] != reproduced[metric]
    }
    if mismatches:
        return {"status": "fail", "reason": "metrics differ", "mismatches": mismatches}
    return {
        "status": "pass",
        "reason": "area, WNS, and DRC count match item by item",
        "metrics": {metric: original[metric] for metric in R2_METRICS},
    }


def _evaluate_r3(
    profile: Mapping[str, Any] | None,
    observations: Mapping[str, Sequence[float]] | None,
) -> dict[str, Any]:
    if not isinstance(profile, Mapping):
        return {
            "status": "unevaluated",
            "reason": "noise threshold T is not calibrated; V3 is not passed",
        }
    n_runs = profile.get("n_runs")
    profiles = profile.get("profiles")
    if not isinstance(n_runs, int) or n_runs < 11 or not profiles:
        return {
            "status": "unevaluated",
            "reason": "R3 requires at least 11 paired runs and calibrated T profiles",
        }
    if not observations:
        return {
            "status": "unevaluated",
            "reason": "no equivalent-input observations provided",
        }
    checks: dict[str, dict[str, Any]] = {}
    for metric, interval in profiles.items():
        if not isinstance(interval, Mapping):
            return {
                "status": "unevaluated",
                "reason": f"profile for {metric} is malformed",
            }
        low, high = interval.get("T_low"), interval.get("T_high")
        values = observations.get(metric)
        if not isinstance(low, (int, float)) or not isinstance(high, (int, float)) or values is None:
            return {
                "status": "unevaluated",
                "reason": f"profile or observations missing for {metric}",
            }
        inside = all(low <= value <= high for value in values)
        checks[metric] = {
            "T_low": low,
            "T_high": high,
            "observed": list(values),
            "inside_T": inside,
        }
    passed = all(item["inside_T"] for item in checks.values())
    return {
        "status": "pass" if passed else "fail",
        "reason": "all observations are inside T" if passed else "observation outside T",
        "checks": checks,
    }


def _evaluate_r4(byte_hashes: Sequence[str] | None) -> dict[str, Any]:
    rate = None
    if byte_hashes:
        if len(byte_hashes) < 2:
            rate = None
        else:
            rate = sum(item == byte_hashes[0] for item in byte_hashes) / len(byte_hashes)
    return {
        "status": "observed",
        "reason": "R4 only observes GDSII sha256 agreement; byte-level reproducibility is not promised",
        "agreement_rate": rate,
        "samples": list(byte_hashes) if byte_hashes else [],
    }


def assess_self_evidence(
    evidence: Mapping[str, Any] | None,
    *,
    has_events: bool,
    has_provenance: bool,
    r3: Mapping[str, Any],
    externally_reproduced: bool,
) -> dict[str, Any]:
    if evidence is None:
        return {
            "level": "S0",
            "basis": ["logs only; no evidence.json provided"],
            "missing": ["machine-readable exit criteria", "append-only events", "calibrated T"],
        }
    try:
        validate_evidence(evidence)
    except ContractError as exc:
        return {
            "level": "S0",
            "basis": ["provided evidence.json is invalid"],
            "error": exc.as_dict(),
            "missing": ["valid evidence.json"],
        }
    basis = ["machine-readable evidence.json validates"]
    missing: list[str] = []
    has_cas = bool(evidence.get("artifacts")) and all(
        isinstance(item, Mapping) and item.get("sha256") for item in evidence["artifacts"]
    )
    if has_events and has_provenance and has_cas:
        level = "S2"
        basis.append("append-only events, provenance, and content digests present")
    else:
        level = "S1"
        if not has_events:
            missing.append("append-only events")
        if not has_provenance:
            missing.append("provenance.json")
        if not has_cas:
            missing.append("artifact sha256 digests")
    t_calibrated = r3.get("status") == "pass"
    if level == "S2" and externally_reproduced and t_calibrated:
        level = "S3"
        basis.append("external reproduction and calibrated T available")
    else:
        if not externally_reproduced:
            missing.append("external reproduction")
        if not t_calibrated:
            missing.append("calibrated T / R3 pass")
    return {"level": level, "basis": basis, "missing": missing}
