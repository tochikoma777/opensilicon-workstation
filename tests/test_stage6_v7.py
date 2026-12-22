"""Stage 6 V7 support: IHP SG13G2 uart_apb calibration targets and aggregation."""

from __future__ import annotations

from ci import run_noise_calibration as cal


def test_ihp_uart_apb_target_uses_locked_config_and_pdk():
    target = cal.PDK_TARGETS["ihp_sg13g2"]
    config = target["config_source"].read_text(encoding="utf-8")
    assert "PDK: ihp-sg13g2" in config
    assert "STD_CELL_LIBRARY: sg13g2_stdcell" in config
    assert target["pdk_root"].as_posix().endswith(
        "c4b8b4e5e7a05f375cca3815d51b3a37721fbf5c"
    )
    assert target["profile"].name == "noise-profile-ihp_sg13g2.json"


def test_aggregate_ihp_profile_uses_pdk_and_design():
    runs = []
    for index in range(11):
        runs.append(
            {
                "variant_id": f"v{index:02d}",
                "status": "pass",
                "label": "reference" if index == 0 else f"rename-{index}",
                "simulation_passed": True,
                "calibration_metrics": {
                    "effective_clock_period_ns": 10.0 + index * 0.01,
                    "wns_ns": 10.0 - index * 0.01,
                    "area_um2": 100.0 + index * 0.1,
                    "power_proxy_mw": 1.0 + index * 0.001,
                    "wire_length_um": 200.0 + index,
                },
            }
        )
    result = cal.aggregate(runs, pdk_id="ihp_sg13g2")
    profile = result["profile"]
    assert profile["calibrated"] is True
    assert profile["design_id"] == "uart_apb"
    assert profile["pdk_id"] == "ihp_sg13g2"
    assert profile["n_runs"] == 11
    assert "IHP SG13G2" in profile["boundary"]
    assert result["calibration"]["status"] == "calibrated"
    assert result["calibration"]["pdk_id"] == "ihp_sg13g2"
