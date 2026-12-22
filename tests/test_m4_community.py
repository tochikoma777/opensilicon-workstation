"""M4 community deliverables: templates, i18n, WASM prototype, V10 honesty."""

from __future__ import annotations

import json
from pathlib import Path

from ci.run_m4_evidence import evaluate_v10, run_m4_evidence
from ci.run_spm_noise_calibration import _variant_specs

ROOT = Path(__file__).resolve().parents[1]

HEADER_FIELDS = [
    "**文件名**",
    "**当前版本**",
    "**对应 tag**",
    "**生成日期**",
    "**维护方**",
    "**上游文档**",
    "**标注约定**",
    "**本文档唯一回答的问题**",
]


def test_rfc_and_contribution_templates_present_with_required_sections():
    rfc = (ROOT / "docs/rfcs/0000-template.md").read_text(encoding="utf-8")
    for heading in ("## 1. 动机", "## 2. 证据等级", "## 4. 兼容影响", "## 5. 验收脚本改动"):
        assert heading in rfc
    assert (ROOT / "docs/rfcs/README.md").is_file()
    pr = (ROOT / ".github/PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")
    assert "新 adapter" in pr and "新 PDK" in pr and "新 demo" in pr
    for name in ("new-adapter.md", "new-pdk.md", "new-demo.md"):
        assert (ROOT / "docs/contribution-templates" / name).is_file()


def test_english_docs_have_header_and_authoritative_pointer():
    for rel in ("README.en.md", "CONTRIBUTING.en.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        for field in HEADER_FIELDS:
            assert field in text, f"{rel} missing {field}"
        assert "authoritative" in text


def test_wasm_layout_adapter_is_experimental_decoupled_and_no_pixel_persistence():
    source = (ROOT / "web/frontend/src/wasmLayoutAdapter.ts").read_text(encoding="utf-8")
    assert "experimental: true" in source
    assert "authoritative: false" in source
    assert "KLayout" in source and "Decoupled" in source
    for forbidden in ("localStorage", "indexedDB", "persistPixels", "toDataURL"):
        assert forbidden not in source
    assert "未获得 + 原因" in source


def test_spm_calibration_has_eleven_unique_variants():
    specs = _variant_specs()
    assert len(specs) == 11
    assert [item["id"] for item in specs] == [f"v{i:02d}" for i in range(11)]
    assert specs[0]["renames"] == {}
    assert all(item["renames"] for item in specs[1:])


def test_v10_without_external_contributors_stays_not_obtained():
    report = evaluate_v10(profile={"design_id": "spm", "calibrated": True, "n_runs": 11, "pdk_id": "sky130a"})
    assert report["external_contributors"]["obtained"] == 0
    assert report["external_contributors"]["status"] == "not_obtained"
    assert "未获得 + 原因" in report["external_contributors"]["reason"]
    assert report["second_demo_calibration"]["status"] == "calibrated"
    assert report["status"] == "not_obtained"


def test_m4_evidence_generator_is_honest(tmp_path):
    report = run_m4_evidence(tmp_path)
    assert (tmp_path / "evidence.json").is_file()
    assert (tmp_path / "v10-community.json").is_file()
    assert report["kind"] == "m4_evidence"
    assert report["all_green"] is False
    assert report["checks"]["wasm_layout_prototype"]["experimental"] is True
    assert report["checks"]["wasm_layout_prototype"]["authoritative"] is False
    assert report["checks"]["v10_community"]["status"] == "not_obtained"
    data = json.loads((tmp_path / "v10-community.json").read_text(encoding="utf-8"))
    assert data["external_contributors"]["status"] == "not_obtained"
