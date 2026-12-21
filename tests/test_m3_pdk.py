"""M3 PDK adapter: IHP config honesty, deck inventory, dual-PDK comparability."""

from __future__ import annotations

import json
from pathlib import Path

from adapters.pdk import PDKAdapter, load_pdk_adapter
from ci.dual_pdk_compare import compare_pdk_runs

ROOT = Path(__file__).resolve().parents[1]


def test_ihp_sg13g2_config_locks_commit_and_deck_inventory(tmp_path):
    adapter = load_pdk_adapter("ihp_sg13g2")
    assert adapter.id == "ihp_sg13g2"
    assert adapter.license == "Apache-2.0"
    assert adapter.locked is True
    assert adapter.digest == "c4b8b4e5e7a05f375cca3815d51b3a37721fbf5c"
    assert "实测锁定" in adapter.raw.get("digest_note", "")
    assert adapter.full_chip["io_cell_library"] == "sg13g2_io"
    assert adapter.full_chip["requires_pad_ring"] is True
    assert adapter.full_chip["requires_seal_ring"] is True
    local = adapter.signoff_deck_inventory()
    if local["installed"]:
        assert local["complete"] is True, local["missing"]
        assert local["found"]["drc"]
        assert local["found"]["io_ring"]
        assert local["found"]["seal_ring"]
    else:
        assert "未获得 + 原因" in local["reason"]
    missing = load_pdk_adapter("ihp_sg13g2", pdk_root=tmp_path).signoff_deck_inventory()
    assert missing["installed"] is False
    assert missing["complete"] is False
    assert "未获得 + 原因" in missing["reason"]


def test_can_compare_requires_locked_pdks_and_matching_keys():
    sky = load_pdk_adapter("sky130a")
    ihp = load_pdk_adapter("ihp_sg13g2")
    decision = sky.can_compare(
        ihp,
        design_revision="rev-a",
        other_design_revision="rev-a",
        rule_set="sky130-drc",
        other_rule_set="sky130-drc",
        run_digests={"a": "run-a", "b": "run-b"},
    )
    assert decision["cross_pdk"] is True
    assert decision["comparable"] is True
    assert decision["better_worse_allowed"] is False
    assert decision["signoff_requires_noise_profile_per_pdk"] is True
    assert decision["values"]["run_digest_a"] == "run-a"
    assert "禁止" in decision["note"]

    same = sky.can_compare(
        sky,
        design_revision="rev-a",
        other_design_revision="rev-b",
        rule_set="rul",
        other_rule_set="rul",
    )
    assert same["comparable"] is False
    assert same["cross_pdk"] is False
    assert same["better_worse_allowed"] is False
    assert "design_revision differs" in same["reasons"]


def test_dual_pdk_compare_never_ranks_cross_pdk_and_requires_per_pdk_noise():
    profile = {
        "design_id": "uart_apb",
        "pdk_id": "sky130a",
        "method": "paired>=11",
        "n_runs": 11,
        "calibrated": True,
        "profiles": [
            {
                "metric": "wns_ns",
                "T_low": -0.1,
                "T_high": 0.1,
                "seed_set_ref": "seed-1",
            }
        ],
    }
    result = compare_pdk_runs(
        [
            {
                "run_id": "sky-run",
                "pdk_id": "sky130a",
                "dut_digest": "a",
                "design_revision": "rev-1",
                "rule_set": "rules-1",
                "run_digest": "digest-a",
                "metrics": {
                    "wns_ns": {"value": 0.12, "threshold": 0.0, "direction": "higher_is_better"},
                    "area_um2": {"value": 100.0, "threshold": None},
                },
                "baseline_metrics": {"wns_ns": 0.1},
                "noise_profile": profile,
            },
            {
                "run_id": "ihp-run",
                "pdk_id": "ihp_sg13g2",
                "design_revision": "rev-1",
                "rule_set": "rules-1",
                "run_digest": "digest-b",
                "metrics": {
                    "wns_ns": {"value": 0.2, "threshold": 0.0, "direction": "higher_is_better"},
                    "area_um2": {"value": 90.0, "threshold": None},
                },
            },
        ],
        design_revision="rev-1",
        rule_set="rules-1",
    )
    assert result["cross_pdk"] is True
    assert result["comparable"] is True
    assert result["better_worse_allowed"] is False
    for metric in result["metrics"]:
        assert metric["comparison_allowed"] is False
        assert metric["display_verdict"] == "not_ranked_cross_pdk"
        assert metric["ranked"] is False
        for entry in metric["per_pdk"]:
            assert entry["display_verdict"] not in ("improved", "degraded")
    wns = next(item for item in result["metrics"] if item["metric"] == "wns_ns")
    sky_entry = next(item for item in wns["per_pdk"] if item["pdk_id"] == "sky130a")
    assert sky_entry["noise_profile_calibrated"] is True
    assert sky_entry["criterion_result"] in ("pass", "within_noise")
    ihp_entry = next(item for item in wns["per_pdk"] if item["pdk_id"] == "ihp_sg13g2")
    assert ihp_entry["noise_profile_calibrated"] is False
    assert ihp_entry["signoff_result"] in ("pass", "fail", "unevaluated")
    assert result["noise_profiles_present"] == {"sky130a": True, "ihp_sg13g2": False}


def test_dual_pdk_compare_requires_two_runs():
    import pytest

    from orchestrator.contracts import ContractError

    with pytest.raises(ContractError):
        compare_pdk_runs([], design_revision="rev", rule_set="rule")
