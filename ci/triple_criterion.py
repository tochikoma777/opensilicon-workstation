"""Build V3 triple-criterion evidence from measured M0 R1/R2 + real T profile."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _latest_bundle(run_id: str, evidence_root: Path) -> Path | None:
    for path in reversed(sorted(evidence_root.glob(f"{run_id}-*"))):
        if (path / "evidence.json").is_file():
            return path
    return None


def build_triple_criterion(
    *,
    noise_profile: Path | str,
    evidence_dir: Path | str,
    m0_evidence_root: Path | str | None = None,
) -> dict[str, Any]:
    evidence_dir = Path(evidence_dir)
    m0_root = Path(m0_evidence_root) if m0_evidence_root else ROOT / "evidence"
    profile = json.loads(Path(noise_profile).read_text(encoding="utf-8"))
    r1_bundle = _latest_bundle("m0-pass-r1", m0_root)
    r2_bundle = _latest_bundle("m0-pass-r2", m0_root)
    reasons: list[str] = []
    evidence: dict[str, Any] = {
        "noise_profile": Path(noise_profile).as_posix(),
        "r1_bundle": str(r1_bundle) if r1_bundle else None,
        "r2_bundle": str(r2_bundle) if r2_bundle else None,
    }
    if r1_bundle is None or r2_bundle is None:
        return {
            "schema_version": "1.0",
            "kind": "triple_criterion",
            "generated_at": _utc_now(),
            "status": "not_passed",
            "reasons": ["未获得 + 原因：缺少 M0 R1/R2 真实证据包"],
            "evidence": evidence,
        }
    r1 = json.loads((r1_bundle / "evidence.json").read_text(encoding="utf-8"))
    r2 = json.loads((r2_bundle / "evidence.json").read_text(encoding="utf-8"))
    m1 = json.loads((r1_bundle / "metrics.json").read_text(encoding="utf-8"))
    m2 = json.loads((r2_bundle / "metrics.json").read_text(encoding="utf-8"))
    geo1 = (r1.get("gds") or {}).get("geometry_digest")
    geo2 = (r2.get("gds") or {}).get("geometry_digest")
    xor1 = (r1.get("xor") or {}).get("design__xor_difference__count")
    xor2 = (r2.get("xor") or {}).get("design__xor_difference__count")
    lvs1 = r1.get("lvs") or {}
    lvs2 = r2.get("lvs") or {}
    geometry_equal = bool(geo1 and geo1 == geo2)
    xor_clean = xor1 == 0 and xor2 == 0
    lvs_match = lvs1.get("netgen") == "MATCH" and lvs2.get("netgen") == "MATCH"
    if not geometry_equal:
        reasons.append("R1/R2 geometry_digest 不一致或缺失")
    if not xor_clean:
        reasons.append("R1/R2 XOR 差异计数不为 0")
    if not lvs_match:
        reasons.append("R1/R2 Netgen LVS 未 MATCH")
    metrics_within_t: dict[str, Any] = {}
    profiles = {
        item["metric"]: item
        for item in profile.get("profiles", [])
        if isinstance(item, dict) and isinstance(item.get("metric"), str)
    }
    for metric in ("area_um2", "wns_ns"):
        delta = None
        if isinstance(m1.get(metric), (int, float)) and isinstance(m2.get(metric), (int, float)):
            delta = float(m2[metric]) - float(m1[metric])
        metric_profile = profiles.get(metric)
        within = False
        if delta is not None and metric_profile is not None:
            within = (
                float(metric_profile["T_low"])
                <= delta
                <= float(metric_profile["T_high"])
            )
        metrics_within_t[metric] = {
            "r1": m1.get(metric),
            "r2": m2.get(metric),
            "delta": delta,
            "T_low": metric_profile.get("T_low") if metric_profile else None,
            "T_high": metric_profile.get("T_high") if metric_profile else None,
            "within_T": within,
        }
        if not within:
            reasons.append(f"指标 {metric} 的 R1/R2 差异不在实测 T 内")
    evidence.update(
        {
            "geometry_digest_r1": geo1,
            "geometry_digest_r2": geo2,
            "geometry_digest_equal": geometry_equal,
            "xor_difference_counts": {"r1": xor1, "r2": xor2},
            "lvs": {
                "r1_netgen": lvs1.get("netgen"),
                "r2_netgen": lvs2.get("netgen"),
                "r1_klayout": lvs1.get("klayout"),
                "r2_klayout": lvs2.get("klayout"),
                "lvs_unique_match": lvs_match,
                "boundary": "M0 Classic flow 仅跑 Netgen LVS；KLayout LVS not_enabled（V1 仍要求双跑）",
            },
            "metrics_within_t": metrics_within_t,
            "T_source": {
                "pdk_id": profile.get("pdk_id"),
                "n_runs": profile.get("n_runs"),
                "method": profile.get("method"),
                "source_ref": profile.get("source_ref"),
            },
            "four_equivalence_layers": [
                "字节等价（sha256 仅观测，不判等价）",
                "几何一致性（geometry_digest/XOR 漂移检查）",
                "连通性等价（LVS MATCH 唯一判据）",
                "功能/时序等价（按噪声 T 判定）",
            ],
        }
    )
    status = "pass" if not reasons else "not_passed"
    return {
        "schema_version": "1.0",
        "kind": "triple_criterion",
        "generated_at": _utc_now(),
        "status": status,
        "reasons": reasons,
        "evidence": evidence,
        "boundary": (
            "三重判据 = 几何摘要一致（+ XOR 漂移检查）∧ LVS 唯一匹配 ∧ 关键指标在 T 内；"
            "LVS 工具边界见 lvs.boundary；XOR 不等于等价"
        ),
    }


def write_triple_criterion(
    *, noise_profile: Path | str, evidence_dir: Path | str
) -> dict[str, Any]:
    report = build_triple_criterion(
        noise_profile=noise_profile, evidence_dir=evidence_dir
    )
    output = Path(evidence_dir) / "triple-criterion.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report
