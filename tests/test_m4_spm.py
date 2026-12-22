"""M4 V9 spm x 3 PDK self-verification tests (no Docker required)."""

from pathlib import Path
import json

from ci import run_spm_3pdk as spm

ROOT = Path(__file__).resolve().parents[1]


def test_spm_demo_assets_present_and_locked_configs():
    demo = ROOT / "demo/spm"
    for rel in (
        "spec.md",
        "rtl/spm.v",
        "tb/tb_spm.v",
        "config_sky130a.yaml",
        "config_ihp_sg13g2.yaml",
        "config_gf180mcu.yaml",
    ):
        assert (demo / rel).is_file(), f"missing demo/spm/{rel}"
    sky = (demo / "config_sky130a.yaml").read_text(encoding="utf-8")
    ihp = (demo / "config_ihp_sg13g2.yaml").read_text(encoding="utf-8")
    assert "DESIGN_NAME: spm" in sky and "PDK: sky130A" in sky
    assert "PDK: ihp-sg13g2" in ihp and "sg13g2_stdcell" in ihp


def test_spm_gf180_unavailable_is_honest():
    target = next(item for item in spm.TARGETS if item.pdk_id == "gf180mcu")
    lock = spm._load_pdk_lock(target)
    assert lock["locked"] is False
    report = spm.run_target(target)
    assert report["status"] == "unavailable"
    assert "未获得 + 原因" in report["reason"]


def test_spm_pairing_without_calibrated_profile_is_unevaluated():
    criterion = spm._pairing_criterion(
        "wns_ns", 1.0, profile=None, direction="higher_is_better"
    )
    assert criterion["result"] == "unevaluated"
    assert "未获得 + 原因" in criterion["reason"]


def test_spm_evidence_report_if_present_is_not_aggregated_green():
    path = ROOT / "evidence/m4/spm-3pdk.json"
    if not path.is_file():
        return
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["kind"] == "v9_spm_3pdk"
    summary = report["summary"]
    assert report["all_green"] == (
        not summary["missing"] and not summary["not_passed"]
    )
