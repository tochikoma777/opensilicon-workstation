"""Programmatic V1~V8 acceptance evaluator (honest: never aggregates to all green)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Mapping, Sequence

from ci.offline_bundle import verify_evidence_bundle, verify_offline_package
from adapters.pdk import load_pdk_adapter

ROOT = Path(__file__).resolve().parents[1]
V_DEFINITIONS = {
    "V1": "基础链路全绿（双跑 DRC/LVS、STA、覆盖率、pad ring GDS、XOR=0）",
    "V2": "断点续跑（杀 S9 重跑 <40%，STALE 传播）",
    "V3": "可复现 R1/R2/R3（T 实测公示 + 三重判据，R4 仅观测）",
    "V4": "需求追踪无断链（must 需求有实现/测试/覆盖/审批边）",
    "V5": "UI 端到端（16 条 + E2E-1~10 + US-1~8 全绿）",
    "V6": "安全与降级（沙箱/边界/资源/降级/灾难恢复自动化测试）",
    "V7": "full-chip 与双工艺（IHP pad+seal ring GDS + SKY/IHP 可对比且各自按 T 签核）",
    "V8": "许可/离线/证据（SBOM/copyleft/离线包/本地 LLM 零外联或 D20/D21 外部 API 真实评测/doctor/reproduce）",
}


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _latest_m0_bundle(root: Path) -> Path | None:
    candidates = sorted((root / "evidence").glob("m0-pass-r1-*"))
    for candidate in reversed(candidates):
        if (candidate / "evidence.json").is_file():
            return candidate
    return None


def _rtl_coverage(root: Path, evidence_dir: Path) -> dict[str, Any] | None:
    candidates: list[Path] = []
    for base in (
        evidence_dir,
        evidence_dir / "rtl-coverage",
        root / "evidence/rtl-coverage",
        root / "evidence/stage7/rtl-coverage",
    ):
        if base.is_dir():
            candidates.extend(
                sorted(base.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            )
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        data = _read_json(path) or {}
        if (
            isinstance(data, dict)
            and data.get("kind") == "rtl_coverage"
            and data.get("design_id") == "uart_apb"
        ):
            try:
                source = str(path.relative_to(root))
            except ValueError:
                source = str(path)
            return {"source": source, "data": data}
    return None


def _evaluate_v1(
    root: Path, m0_bundle: Path | None, evidence_dir: Path
) -> dict[str, Any]:
    reasons: list[str] = []
    evidence: dict[str, Any] = {}
    if m0_bundle is None:
        return {
            "status": "not_passed",
            "reasons": ["未获得 + 原因：缺少 M0 真实证据包"],
            "evidence": {},
        }
    doc = _read_json(m0_bundle / "evidence.json") or {}
    metrics = _read_json(m0_bundle / "metrics.json") or {}
    evidence["bundle"] = str(m0_bundle.relative_to(root))
    gds = doc.get("gds", {})
    drc = doc.get("drc", {})
    lvs = doc.get("lvs", {})
    sta = doc.get("sta", {})
    xor = doc.get("xor", {})
    stage8_fullchip = _read_json(evidence_dir / "sky130-fullchip.json")
    second_lvs = _read_json(evidence_dir / "second-lvs.json")
    pad_ring_present = gds.get("pad_ring") is True
    if (
        not pad_ring_present
        and isinstance(stage8_fullchip, dict)
        and stage8_fullchip.get("status") == "pass"
        and stage8_fullchip.get("pad_ring_present") is True
    ):
        fullchip_gds = stage8_fullchip.get("gds_path")
        if isinstance(fullchip_gds, str) and Path(fullchip_gds).is_file():
            pad_ring_present = True
            evidence["gds_pad_ring_source"] = {
                "evidence": "sky130-fullchip.json",
                "gds_path": fullchip_gds,
                "gds_sha256": stage8_fullchip.get("gds_sha256"),
                "direct_pad_instance_count": (
                    (stage8_fullchip.get("gds_inspection") or {}).get(
                        "direct_pad_instance_count"
                    )
                ),
            }
    second_lvs_match = False
    if (
        isinstance(second_lvs, dict)
        and second_lvs.get("status") == "pass"
        and second_lvs.get("result") == "MATCH"
        and (second_lvs.get("klayout_comparer") or {}).get("matched") is True
        and (second_lvs.get("netgen") or {}).get("status") == "MATCH"
    ):
        second_lvs_match = True
        evidence["second_lvs"] = {
            "status": "MATCH",
            "tool": second_lvs.get("tool"),
            "evidence": "second-lvs.json",
        }
    evidence["gds_pad_ring"] = pad_ring_present
    evidence["gds_seal_ring"] = gds.get("seal_ring")
    evidence["drc"] = {"magic": drc.get("magic"), "klayout": drc.get("klayout"), "antenna": drc.get("antenna")}
    evidence["lvs"] = {"netgen": lvs.get("netgen"), "klayout": lvs.get("klayout"), "second_lvs": "MATCH" if second_lvs_match else None}
    evidence["sta_met"] = sta.get("met")
    evidence["xor_count"] = xor.get("design__xor_difference__count")
    rtl_coverage = _rtl_coverage(root, evidence_dir)
    if rtl_coverage is None:
        coverage = None
        evidence["coverage"] = None
        reasons.append("未采集 RTL line/condition/FSM/toggle 覆盖率（D20/L-3）")
    else:
        coverage_report = rtl_coverage["data"]
        cov = coverage_report.get("coverage") if isinstance(coverage_report.get("coverage"), dict) else {}
        coverage = {
            "source": rtl_coverage["source"],
            "status": coverage_report.get("status"),
            "simulation_passed": coverage_report.get("simulation_passed"),
            "line_percent": cov.get("line_percent"),
            "branch_percent": cov.get("branch_percent"),
            "condition_percent": cov.get("condition_percent"),
            "toggle_percent": cov.get("toggle_percent"),
            "line_condition_percent": cov.get("line_condition_percent"),
            "threshold_percent": coverage_report.get("threshold_percent"),
            "fsm_coverage": coverage_report.get("fsm_coverage"),
            "reasons": coverage_report.get("reasons"),
        }
        evidence["coverage"] = coverage
        value = cov.get("line_condition_percent")
        threshold = float(coverage_report.get("threshold_percent") or 90.0)
        if coverage_report.get("status") != "pass" or coverage_report.get("simulation_passed") is not True:
            detail = coverage_report.get("reasons") or f"status={coverage_report.get('status')}"
            reasons.append(f"RTL 仿真/覆盖率未通过：{detail}")
        elif value is None or float(value) < threshold:
            reasons.append(f"RTL line/condition 覆盖率 {value}% 低于阈值 {threshold}%")
        if cov.get("toggle_percent") is None:
            reasons.append("未采集 RTL 翻转覆盖率")
        if not coverage_report.get("fsm_coverage"):
            reasons.append("未采集 RTL 状态机覆盖率")
    if drc.get("magic") != 0:
        reasons.append("Magic DRC 未达成 0 违例")
    if drc.get("klayout") != 0:
        reasons.append("KLayout DRC 未达成 0 违例")
    if lvs.get("netgen") != "MATCH":
        reasons.append("Netgen LVS 未 MATCH")
    if lvs.get("klayout") != "MATCH" and not second_lvs_match:
        reasons.append("KLayout LVS 未执行 MATCH，且无第二 LVS 连通性证据")
    if sta.get("met") is not True:
        reasons.append("STA 未全 corner 收敛")
    if pad_ring_present is not True:
        reasons.append("GDS 未含 pad ring")
    if xor.get("design__xor_difference__count") != 0:
        reasons.append("XOR 差异计数不为 0")
    return {
        "status": "pass" if not reasons else "not_passed",
        "reasons": reasons,
        "evidence": evidence,
    }


def _evaluate_v2(root: Path) -> dict[str, Any]:
    reports = sorted((root / "runs").glob("v2-check*/report.json"))
    if not reports:
        return {
            "status": "not_passed",
            "reasons": ["未获得 + 原因：无 V2 断点续跑报告"],
            "evidence": {},
        }
    report_path = reports[-1]
    report = _read_json(report_path) or {}
    reasons: list[str] = []
    if report.get("status") != "pass":
        reasons.append(f"V2 报告状态 {report.get('status')}")
    if report.get("killed_container") is not True:
        reasons.append("未实际杀掉 S9 容器")
    if report.get("threshold_under_0_40_met") is not True:
        ratio = report.get("resume_to_full_ratio")
        reasons.append(f"恢复耗时占比 {ratio} 未满足 <0.40")
    if report.get("stale_nodes") != ["S10", "S11", "S12", "S13", "S14", "S15", "S9"] and not set(
        ["S9", "S10", "S11", "S12", "S13", "S14", "S15"]
    ).issubset(set(report.get("stale_nodes") or [])):
        reasons.append("STALE 传播节点不符合预期")
    if report.get("s9_attempt") != 2:
        reasons.append(f"S9 attempt={report.get('s9_attempt')} 非 2")
    return {
        "status": "pass" if not reasons else "not_passed",
        "reasons": reasons,
        "evidence": {
            "report": str(report_path.relative_to(root)),
            "resume_to_full_ratio": report.get("resume_to_full_ratio"),
            "stale_nodes": report.get("stale_nodes"),
            "s9_attempt": report.get("s9_attempt"),
            "killed_container": report.get("killed_container"),
        },
    }


def _evaluate_v3(root: Path, m0_bundle: Path | None, evidence_dir: Path) -> dict[str, Any]:
    reasons: list[str] = []
    evidence: dict[str, Any] = {}
    if m0_bundle is None:
        return {
            "status": "not_passed",
            "reasons": ["未获得 + 原因：缺少 M0 真实证据包，无法判定 R1/R2/R3/T"],
            "evidence": {},
        }
    reproducibility = _read_json(m0_bundle / "reproducibility.json") or {}
    evidence["reproducibility_file"] = str((m0_bundle / "reproducibility.json").relative_to(root))
    evidence["r1"] = reproducibility.get("r1", {}).get("status")
    evidence["r2"] = reproducibility.get("r2", {}).get("status")
    evidence["r3"] = reproducibility.get("r3", {}).get("status")
    evidence["r4"] = {
        "status": reproducibility.get("r4", {}).get("status"),
        "agreement_rate": reproducibility.get("r4", {}).get("agreement_rate"),
    }
    if reproducibility.get("r1", {}).get("status") != "pass":
        reasons.append("R1 未通过")
    if reproducibility.get("r2", {}).get("status") != "pass":
        reasons.append("R2 未通过")
    if reproducibility.get("r3", {}).get("status") != "pass":
        reasons.append("R3 未通过：未获得实测噪声阈值 T 标定（≥11 次配对/等价变体运行）")
    noise_files = sorted(evidence_dir.glob("noise-profile*.json")) if evidence_dir.is_dir() else []
    calibrated = False
    for noise_file in noise_files:
        data = _read_json(noise_file) or {}
        if (
            data.get("calibrated") is True
            and data.get("n_runs", 0) >= 11
            and data.get("design_id") == "uart_apb"
            and data.get("pdk_id") in ("sky130a", "ihp_sg13g2")
            and not str(data.get("source_ref", "")).startswith("fixture")
        ):
            calibrated = True
            try:
                evidence["calibrated_noise_profile"] = noise_file.relative_to(root).as_posix()
            except ValueError:
                evidence["calibrated_noise_profile"] = noise_file.as_posix()
    if not calibrated:
        reasons.append("未获得真实 T 标定（fixture NoiseProfile 不作为 V3 通过依据）")
    else:
        reasons = [item for item in reasons if "R3" not in item]
    triple = _read_json(evidence_dir / "triple-criterion.json")
    evidence["triple_criterion"] = triple
    if not isinstance(triple, dict) or triple.get("status") != "pass":
        reasons.append("三重判据（几何摘要一致 + LVS 唯一匹配 + 指标在 T 内）未全部具备")
    return {
        "status": "pass" if not reasons else "not_passed",
        "reasons": reasons,
        "evidence": evidence,
    }


def _evaluate_v4(root: Path, traceability: Mapping[str, Any] | None) -> dict[str, Any]:
    reasons: list[str] = []
    evidence: dict[str, Any] = {}
    if not traceability:
        return {
            "status": "not_passed",
            "reasons": ["未获得 + 原因：无 traceability 投影证据"],
            "evidence": {},
        }
    gaps = traceability.get("gaps") or {}
    evidence["requirements"] = len(traceability.get("requirements") or [])
    evidence["tests"] = len(traceability.get("tests") or [])
    evidence["edges"] = len(traceability.get("edges") or [])
    evidence["gaps"] = {
        "requirements_without_tests": gaps.get("requirements_without_tests", []),
        "tests_without_requirements": gaps.get("tests_without_requirements", []),
        "edges_without_requirement": gaps.get("edges_without_requirement", []),
    }
    if traceability.get("empty_reason"):
        reasons.append(str(traceability["empty_reason"]))
    if not traceability.get("edges"):
        reasons.append("追踪边为空")
    if gaps.get("requirements_without_tests"):
        reasons.append("存在无测试的需求")
    if gaps.get("tests_without_requirements"):
        reasons.append("存在无需求的测试")
    if gaps.get("edges_without_requirement"):
        reasons.append("存在无需求的追踪边")
    if not traceability.get("requirements"):
        reasons.append("未获得需求清单")
    return {
        "status": "pass" if not reasons else "not_passed",
        "reasons": reasons,
        "evidence": evidence,
    }


def _evaluate_v5(root: Path, ui_audit: Mapping[str, Any] | None) -> dict[str, Any]:
    if not ui_audit:
        return {
            "status": "not_passed",
            "reasons": ["未获得 + 原因：无 UI audit 报告"],
            "evidence": {},
        }
    reasons: list[str] = []
    summary = ui_audit.get("acceptance_summary") or {}
    if summary.get("fully_green") is not True:
        reasons.append(
            f"16 条 UI 验收未全绿（pass={summary.get('pass')}/{summary.get('total')}）"
        )
    if (ui_audit.get("e2e") or {}).get("status") != "pass":
        reasons.append(
            (ui_audit.get("e2e") or {}).get("reason")
            or "Playwright E2E-1~10 未通过"
        )
    if ui_audit.get("screen_count") != 9:
        reasons.append(f"9 核心屏未收口（screen_count={ui_audit.get('screen_count')}）")
    return {
        "status": "pass" if not reasons else "not_passed",
        "reasons": reasons,
        "evidence": {
            "acceptance_summary": summary,
            "screen_count": ui_audit.get("screen_count"),
            "e2e_status": (ui_audit.get("e2e") or {}).get("status"),
        },
    }


def _evaluate_v6(root: Path) -> dict[str, Any]:
    reasons: list[str] = []
    test_file = root / "tests/test_sandbox_v6.py"
    evidence: dict[str, Any] = {
        "sandbox_test_file": test_file.is_file(),
        "seccomp_profile": (root / "deploy/sandbox/seccomp.json").is_file(),
        "adapter_sandbox_config": "sandbox:" in (root / "adapters/librelane/adapter.yaml").read_text(encoding="utf-8"),
    }
    if not test_file.is_file():
        reasons.append("缺少 V6 自动化测试文件")
    else:
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", str(test_file), "-q"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        evidence["pytest_returncode"] = completed.returncode
        evidence["pytest_summary"] = (completed.stdout or "").strip().splitlines()[-1:]
        if completed.returncode != 0:
            reasons.append("V6 自动化测试未全绿")
    if not evidence["seccomp_profile"]:
        reasons.append("缺少 seccomp 默认拒绝配置")
    if not evidence["adapter_sandbox_config"]:
        reasons.append("adapter 未声明 sandbox 配置")
    return {
        "status": "pass" if not reasons else "not_passed",
        "reasons": reasons,
        "evidence": evidence,
    }


def _evaluate_v7(root: Path, evidence_dir: Path) -> dict[str, Any]:
    ihp = load_pdk_adapter("ihp_sg13g2")
    inventory = ihp.signoff_deck_inventory()
    reasons: list[str] = []
    fullchip = _read_json(evidence_dir / "ihp-fullchip.json")
    dual = _read_json(evidence_dir / "dual-pdk-compare.json")
    evidence: dict[str, Any] = {
        "ihp_pdk_locked": ihp.locked,
        "ihp_deck_inventory": {
            key: inventory.get(key)
            for key in ("locked", "installed", "complete", "missing", "reason")
        },
        "ihp_fullchip_status": (fullchip or {}).get("status"),
        "ihp_fullchip_reason": (fullchip or {}).get("reason"),
        "ihp_fullchip_gds": (fullchip or {}).get("gds_path"),
        "pad_ring_present": (fullchip or {}).get("pad_ring_present"),
        "seal_ring_present": (fullchip or {}).get("seal_ring_present"),
        "dual_pdk_compare": bool(dual),
    }
    if not ihp.locked:
        reasons.append("未获得 IHP SG13G2 锁定 PDK digest（未拉取 IHP-Open-PDK）")
    elif not inventory.get("complete"):
        reasons.append("IHP full-chip 签核 deck/io/seal ring 资产未齐备")
    if not isinstance(fullchip, dict):
        reasons.append("未获得 IHP full-chip 运行记录 evidence/m3/ihp-fullchip.json")
    elif fullchip.get("status") != "pass":
        reasons.append(
            (fullchip.get("reason") or "IHP full-chip 流程未产出含 pad ring + seal ring 的 GDSII")
        )
    else:
        gds_path = fullchip.get("gds_path")
        if not isinstance(gds_path, str) or not Path(gds_path).is_file():
            reasons.append(f"未获得 IHP full-chip GDS 文件：{gds_path}")
        if fullchip.get("pad_ring_present") is not True:
            reasons.append("IHP GDS 未检测到 pad ring")
        if fullchip.get("seal_ring_present") is not True:
            reasons.append("IHP GDS 未检测到 seal ring")
    if not isinstance(dual, dict):
        reasons.append("双 PDK 对比证据缺失")
    else:
        if dual.get("comparable") is not True:
            reasons.append("双 PDK 真实对比不可比或未获得")
        for metric in dual.get("metrics", []):
            if metric.get("comparison_allowed") is True and metric.get("cross_pdk"):
                reasons.append("跨 PDK 出现允许优劣比较的指标")
        present = dual.get("noise_profiles_present") or {}
        if not present.get("sky130a") or not present.get("ihp_sg13g2"):
            reasons.append(
                "两工艺未各自按实测 NoiseProfile 签核（IHP SG13G2 NoiseProfile 未标定）"
            )
    return {
        "status": "pass" if not reasons else "not_passed",
        "reasons": reasons,
        "evidence": evidence,
    }


def _evaluate_v8(root: Path, evidence_dir: Path) -> dict[str, Any]:
    reasons: list[str] = []
    evidence: dict[str, Any] = {}
    root = root.resolve()
    evidence_dir = evidence_dir.resolve() if evidence_dir.is_absolute() else (root / evidence_dir).resolve()

    def rel(path: Path) -> str:
        try:
            return path.resolve().relative_to(root).as_posix()
        except ValueError:
            return path.resolve().as_posix()

    def load_artifact(name: str) -> tuple[dict[str, Any] | None, str | None]:
        for base in (evidence_dir, root / "evidence/m3"):
            candidate = base / name
            if candidate.is_file():
                return _read_json(candidate), rel(candidate)
        return None, None

    sbom, sbom_path = load_artifact("sbom.json")
    matrix, matrix_path = load_artifact("compliance-matrix.json")
    evidence["sbom_present"] = bool(sbom)
    evidence["compliance_matrix_present"] = bool(matrix)
    evidence["sbom_path"] = sbom_path
    evidence["compliance_matrix_path"] = matrix_path
    if not sbom or sbom.get("license_check", {}).get("status") != "pass":
        reasons.append("license-check 未通过或缺少 SBOM")
    if not matrix or matrix.get("copyleft_source_offers_complete") is not True:
        reasons.append("copyleft 源码获取方式未齐备")
    offline, offline_path = load_artifact("offline-verification.json")
    evidence["offline_verification"] = offline
    evidence["offline_verification_path"] = offline_path
    if not isinstance(offline, dict) or offline.get("package_status") != "pass":
        reasons.append("离线证据包未通过断网校验")

    # D20/D21: local zero-external LLM remains the preferred path; when hardware
    # cannot host a suitable local model, a real OpenAI-compatible API evaluation
    # counts for V8 as long as the non-local data boundary is recorded honestly.
    llm_candidates = sorted(evidence_dir.glob("local-llm-eval-*.json")) if evidence_dir.is_dir() else []
    local_llm: dict[str, Any] | None = None
    api_llm: dict[str, Any] | None = None
    api_llm_path: str | None = None
    local_llm_path: str | None = None
    for candidate in llm_candidates:
        data = _read_json(candidate) or {}
        provider = data.get("provider")
        if data.get("status") == "ok" and provider in ("ollama", "local_llm"):
            local_llm = data
            local_llm_path = rel(candidate)
            break
        if (
            data.get("status") == "ok"
            and provider in ("openai_compatible", "openai_compatible_endpoint")
            and isinstance(data.get("samples"), list)
            and any(sample.get("status") == "succeeded" for sample in data["samples"])
        ):
            api_llm = data
            api_llm_path = rel(candidate)
    evidence["local_llm_status"] = (local_llm or {}).get("status")
    evidence["api_llm_eval_status"] = (api_llm or {}).get("status")
    evidence["api_llm_eval_path"] = api_llm_path
    evidence["local_zero_external_gap"] = local_llm is None
    if local_llm is not None:
        evidence["llm_mode"] = "local_zero_external"
        evidence["local_llm_path"] = local_llm_path
    elif api_llm is not None:
        evidence["llm_mode"] = "openai_compatible_api_real_eval_D21_gap"
        evidence["api_llm_model"] = api_llm.get("model")
        evidence["api_llm_boundary"] = api_llm.get("boundary")
        evidence["local_zero_external_gap_reason"] = (
            "本机 8GB 显存无法部署非量化 7B，本地零外联 LLM 记为缺口/延期项；"
            "当前使用负责人提供的外部 OpenAI-compatible API（数据发往该端点、费用由负责人承担，非本地零外联）"
        )
    else:
        reason = (api_llm or local_llm or {}).get("reason") or "未获得可用本地开源 LLM 端点/模型或真实 API 评测证据"
        reasons.append(f"本地 LLM 零外联与真实 API 评测均未跑通：{reason}")
    doctor_evidence, doctor_path = load_artifact("doctor-reproduce.json")
    evidence["doctor_reproduce"] = doctor_evidence
    evidence["doctor_reproduce_path"] = doctor_path
    if not isinstance(doctor_evidence, dict) or doctor_evidence.get("status") != "pass":
        reasons.append("osw doctor / reproduce 证据未获得或未通过")
    return {
        "status": "pass" if not reasons else "not_passed",
        "reasons": reasons,
        "evidence": evidence,
    }


def evaluate_v_checks(
    root: Path | str = ROOT,
    *,
    ui_audit: Mapping[str, Any] | None = None,
    traceability: Mapping[str, Any] | None = None,
    extra_inputs: Mapping[str, Any] | None = None,
    evidence_dir: Path | str | None = None,
) -> dict[str, Any]:
    root = Path(root)
    evidence_dir = Path(evidence_dir) if evidence_dir else root / "evidence/m3"
    m0_bundle = _latest_m0_bundle(root)
    results = {
        "V1": _evaluate_v1(root, m0_bundle, evidence_dir),
        "V2": _evaluate_v2(root),
        "V3": _evaluate_v3(root, m0_bundle, evidence_dir),
        "V4": _evaluate_v4(root, traceability),
        "V5": _evaluate_v5(root, ui_audit),
        "V6": _evaluate_v6(root),
        "V7": _evaluate_v7(root, evidence_dir),
        "V8": _evaluate_v8(root, evidence_dir),
    }
    for key, value in results.items():
        value["definition"] = V_DEFINITIONS[key]
    green = all(value["status"] == "pass" for value in results.values())
    return {
        "schema_version": "1.0",
        "kind": "v_checks",
        "generated_at": _utc_now(),
        "all_green": green,
        "summary": {
            "pass": sum(1 for item in results.values() if item["status"] == "pass"),
            "not_passed": sum(1 for item in results.values() if item["status"] != "pass"),
            "total": len(results),
        },
        "checks": results,
        "note": "V1~V8 逐项程序化判定；未真实跑/未通过项写明原因与再评估信号，不聚合为全绿",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.v_checks")
    parser.add_argument("--output")
    parser.add_argument("--evidence-dir")
    parser.add_argument("--ui-audit")
    parser.add_argument("--traceability")
    args = parser.parse_args(argv)
    ui_audit = _read_json(Path(args.ui_audit)) if args.ui_audit else None
    traceability = _read_json(Path(args.traceability)) if args.traceability else None
    report = evaluate_v_checks(
        ui_audit=ui_audit,
        traceability=traceability,
        evidence_dir=Path(args.evidence_dir) if args.evidence_dir else None,
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        print(rendered)
    return 0 if report["all_green"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
