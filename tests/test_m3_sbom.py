"""M3 SBOM/compliance matrix, offline bundle and compose smoke checks."""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest

from ci.compose_smoke import COMPOSE_FILE, run_compose_smoke
from ci.offline_bundle import (
    build_offline_package,
    verify_evidence_bundle,
    verify_offline_package,
)
from ci.sbom import FOUR_FREES, build_compliance_matrix, build_sbom
from orchestrator.contracts import ContractError

ROOT = Path(__file__).resolve().parents[1]
_sample_candidates = (
    sorted((ROOT / "evidence").glob("m0-pass-r1-*"))
    if (ROOT / "evidence").is_dir()
    else []
)
SAMPLE_BUNDLE = _sample_candidates[0] if _sample_candidates else None


def test_sbom_and_compliance_matrix_are_deterministic_and_exclude_e3():
    sbom = build_sbom(generated_at="2026-12-21T00:00:00Z")
    assert sbom["format"] == "osw-sbom"
    assert sbom["project"]["license"] == "Apache-2.0"
    assert sbom["license_check"]["status"] == "pass"
    assert sbom["component_count"] == len(sbom["components"])
    assert sbom["e3_assertions"]["included_in_deterministic_fields"] is False
    types = {item["type"] for item in sbom["components"]}
    assert {"python", "node", "eda", "eda-copyleft"} <= types
    copyleft_names = {
        item["name"] for item in sbom["components"] if item["type"] == "eda-copyleft"
    }
    assert {"opensta", "klayout", "iverilog", "verilator"} <= copyleft_names
    again = build_sbom(generated_at="2026-12-21T00:00:00Z")
    assert again == sbom

    matrix = build_compliance_matrix(sbom=sbom)
    assert matrix["license_check_status"] == "pass"
    assert matrix["copyleft_source_offers_complete"] is True
    assert matrix["e3_assertions_excluded_from_sbom"] is True
    assert matrix["four_kinds_of_free"] == FOUR_FREES
    assert "tapeout_channel" in matrix["four_kinds_of_free"]
    assert "不是免费" in matrix["four_kinds_of_free"]["tapeout_channel"]
    assert all(row["source_offer_ok"] for row in matrix["copyleft_components"])


def test_offline_bundle_verify_pack_and_verify_package(tmp_path):
    if SAMPLE_BUNDLE is None or not SAMPLE_BUNDLE.is_dir():
        pytest.skip("未获得 + 原因：缺少本地 M0 证据包（evidence/ 不入库）")
    report = verify_evidence_bundle(SAMPLE_BUNDLE)
    assert report["status"] == "pass", report["issues"]
    assert report["offline_ready"] is True
    assert report["html_self_contained"] is True
    package = tmp_path / "offline.zip"
    built = build_offline_package(SAMPLE_BUNDLE, package)
    assert built["status"] == "pass"
    assert package.is_file()
    with pytest.raises(FileExistsError):
        build_offline_package(SAMPLE_BUNDLE, package)
    verified = verify_offline_package(package)
    assert verified["status"] == "pass", verified["issues"]
    assert verified["offline_ready"] is True
    assert verified["run_id"] == report["run_id"]


def test_offline_bundle_detects_tamper_and_external_resource(tmp_path):
    if SAMPLE_BUNDLE is None or not SAMPLE_BUNDLE.is_dir():
        pytest.skip("未获得 + 原因：缺少本地 M0 证据包（evidence/ 不入库）")
    copied = tmp_path / "bundle"
    shutil.copytree(SAMPLE_BUNDLE, copied)
    (copied / "index.html").write_text(
        '<!doctype html><html><head><script src="https://cdn.example/x.js"></script></head><body>bad</body></html>',
        encoding="utf-8",
    )
    report = verify_evidence_bundle(copied)
    assert report["status"] == "fail"
    assert any("self-contained" in issue for issue in report["issues"])
    assert any("external network" in issue for issue in report["issues"])
    with pytest.raises(ContractError):
        build_offline_package(copied, tmp_path / "bad.zip")

    tampered = tmp_path / "tampered"
    shutil.copytree(SAMPLE_BUNDLE, tampered)
    evidence = json.loads((tampered / "evidence.json").read_text(encoding="utf-8"))
    evidence["run_id"] = "tampered-run"
    evidence["claims"] = []
    (tampered / "evidence.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tampered_report = verify_evidence_bundle(tampered)
    assert tampered_report["status"] == "fail"
    assert any(
        "invalid" in issue or "inconsistent" in issue
        for issue in tampered_report["issues"]
    )


def test_compose_file_is_valid_and_has_locked_worker_image(tmp_path):
    assert COMPOSE_FILE.is_file()
    report = run_compose_smoke()
    assert report["status"] in ("pass", "unavailable")
    assert all(item["ok"] for item in report["checks"])
    assert report["base_image_pin"]["locked"] is True
    assert report["base_image_pin"]["pinned_digests"]

    missing = tmp_path / "missing.yml"
    failed = run_compose_smoke(compose_file=missing)
    assert failed["status"] == "fail"
    assert "missing" in failed["reason"]
