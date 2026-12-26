"""M3 release evidence: UI audit, E2E boundary, V1~V8 evaluator, M3 evidence runner."""

from __future__ import annotations

import json
from pathlib import Path

from ci.run_e2e import (
    EXPECTED_E2E,
    EXPECTED_US,
    _playwright_passed_titles,
    _scenario_ids,
    run_e2e,
)
from ci.run_m3_evidence import run_evidence as run_m3_evidence
from ci.ui_audit import contrast_ratio, run_ui_audit
from ci.v_checks import evaluate_v_checks

ROOT = Path(__file__).resolve().parents[1]


def test_contrast_ratio_meets_wcag_aa_for_token_pairs():
    assert contrast_ratio("#e5e7eb", "#0b1120") >= 4.5
    assert contrast_ratio("#94a3b8", "#0b1120") >= 4.5
    assert contrast_ratio("#f8fafc", "#475569") >= 4.5


def test_ui_audit_reports_nine_screens_drawers_palette_and_honest_16():
    report = run_ui_audit(ROOT)
    assert report["screen_count"] == 9
    assert report["drawer_count"] >= 3
    assert all(
        [
            report["command_palette"]["component_exists"],
            report["command_palette"]["shortcut_cmd_k"],
            report["command_palette"]["escape_closes"],
            report["command_palette"]["dialog_role"],
        ]
    )
    assert len(report["acceptance_16"]) == 16
    assert report["ui_is_truth"] is False
    summary = report["acceptance_summary"]
    assert summary["total"] == 16
    assert summary["pass"] + summary["partial"] + summary["not_obtained"] == 16
    if report["e2e"]["status"] != "pass":
        assert summary["fully_green"] is False
        assert any(item["status"] == "not_obtained" for item in report["acceptance_16"])

    fake_e2e = {"status": "pass", "scenarios": [], "us_scenarios": []}
    with_fake = run_ui_audit(ROOT, e2e_report=fake_e2e)
    assert with_fake["e2e"]["status"] == "fail"
    assert not any(
        item["id"] == 16 and item["status"] == "pass"
        for item in with_fake["acceptance_16"]
    )


def test_e2e_runner_is_honest_when_browser_dependencies_absent():
    report = run_e2e()
    assert report["status"] in ("pass", "not_obtained", "fail")
    if report["status"] != "pass":
        assert "未获得 + 原因" in report["reason"] or report["reason"]
    assert report["scenarios"] == [f"E2E-{index}" for index in range(1, 11)]
    assert report["us_scenarios"] == [f"US-{index}" for index in range(1, 9)]
    sample_stdout = (
        "  ✓  1 [chromium] › e2e/e2e-1-10.spec.ts:12:1 › E2E-1 onboarding (177ms)\n"
        "  ✓ 12 [chromium] › e2e/e2e-us1.spec.ts:188:1 › US-1 quality: a11y (835ms)\n"
        "  ✘  2 [chromium] › e2e/e2e-us1.spec.ts:53:1 › E2E-US1 failed (1.2s)\n"
    )
    titles = _playwright_passed_titles(sample_stdout)
    assert titles == ["E2E-1 onboarding", "US-1 quality: a11y"]
    assert _scenario_ids(titles, EXPECTED_E2E) == ["E2E-1"]
    assert _scenario_ids(titles, EXPECTED_US) == ["US-1"]


def test_v_checks_never_aggregate_missing_evidence_to_green(tmp_path):
    report = evaluate_v_checks(ROOT, evidence_dir=tmp_path / "empty-evidence")
    assert report["all_green"] is False
    assert report["summary"]["total"] == 8
    assert set(report["checks"]) == {f"V{index}" for index in range(1, 9)}
    assert report["checks"]["V3"]["status"] == "not_passed"
    assert any("T" in reason for reason in report["checks"]["V3"]["reasons"])
    assert report["checks"]["V7"]["status"] == "not_passed"
    assert any("IHP" in reason for reason in report["checks"]["V7"]["reasons"])
    assert report["checks"]["V8"]["status"] == "not_passed"
    for check in report["checks"].values():
        if check["status"] != "pass":
            assert check["reasons"]


def test_v1_does_not_pass_core_only_gds_without_klayout_lvs_or_pad_ring():
    report = evaluate_v_checks(ROOT, evidence_dir=ROOT / "evidence/m3")
    v1 = report["checks"]["V1"]
    if v1["evidence"]:
        if v1["evidence"].get("gds_pad_ring") is not True:
            assert v1["status"] == "not_passed"
        if v1["evidence"].get("lvs", {}).get("klayout") != "MATCH":
            assert v1["status"] == "not_passed"


def test_m3_evidence_generator_produces_real_honest_bundle(tmp_path):
    output_dir = tmp_path / "out"
    summary = run_m3_evidence(
        run_id="m3-unit-001",
        db_path=tmp_path / "events.sqlite3",
        workspace=tmp_path / "workspace",
        output_dir=output_dir,
    )
    assert (output_dir / "evidence.json").is_file()
    assert summary["event_count"] > 0
    assert summary["evidence_screen"]["ui_is_truth"] is False
    assert summary["evidence_screen"]["publishable"] is False
    assert summary["evidence_screen"]["ci_bot_visible"] is True
    assert summary["evidence_export"]["export_allowed"] is True
    assert summary["evidence_export"]["offline_ready"] is True
    assert summary["sbom"]["license_check"] == "pass"
    assert summary["sbom"]["component_count"] > 0
    if summary["offline"]["package_status"] == "pass":
        assert summary["offline"]["offline_ready"] is True
    else:
        assert summary["offline"]["package_status"] == "unavailable"
        assert "未获得 + 原因" in summary["offline"]["reason"]
    assert summary["v_checks_all_green"] is False
    assert summary["b1_noise_calibration"]["status"] == "not_obtained"
    assert "未获得 + 原因" in summary["b1_noise_calibration"]["reason"]
    assert summary["b2_local_llm"]["status"] in ("unavailable", "ok")
    if summary["b2_local_llm"]["status"] != "ok":
        assert "未获得 + 原因" in summary["b2_local_llm"]["boundary"]
    assert summary["v_checks"]["V3"]["status"] == "not_passed"
    assert summary["v_checks"]["V7"]["status"] == "not_passed"
    assert summary["v_checks"]["V8"]["status"] == "not_passed"
    for name in (
        "sbom.json",
        "compliance-matrix.json",
        "offline-verification.json",
        "dual-pdk-compare.json",
        "ui-audit.json",
        "v-checks.json",
        "evidence-screen.json",
        "traceability.json",
        "tile.json",
        "doctor-reproduce.json",
    ):
        assert (output_dir / name).is_file(), f"missing {name}"
    # Evidence export bundle is self-contained and immutable.
    export_files = list((output_dir / "exports").glob("*.zip"))
    assert export_files
    try:
        run_m3_evidence(
            run_id="m3-unit-002",
            db_path=tmp_path / "events-2.sqlite3",
            workspace=tmp_path / "workspace-2",
            output_dir=output_dir,
        )
    except FileExistsError:
        pass
    else:
        raise AssertionError("M3 evidence generator must refuse overwriting evidence")
