"""Minimal noise script and R2 sentinel behavior tests."""

from __future__ import annotations

import json

from ci.calibrate_noise import main as calibrate_main
from ci.noise import calibrate_noise
from ci.r2_sentinel import build_sentinel_report, compare_r2, main as sentinel_main

METRICS = {
    "area_um2": 1234.5,
    "wns_ns": 0.125,
    "drc_violations": 0,
    "effective_clock_period_ns": 1.25,
    "power_proxy_mw": 12.4,
    "wire_length_um": 4200.0,
}


def test_noise_script_never_declares_t_calibrated_or_v3_passed():
    few = calibrate_noise(
        [METRICS] * 2, design_id="uart_apb", pdk_id="sky130a"
    )
    assert few["status"] == "uncalibrated"
    assert few["t_calibrated"] is False
    assert few["adopted"] is False
    assert few["v3"] == "not_evaluated"
    assert few["profile_candidate"] is None

    runs = [
        {**METRICS, "wns_ns": 0.1 + index * 0.001} for index in range(11)
    ]
    candidate = calibrate_noise(
        runs, design_id="uart_apb", pdk_id="sky130a", seed_set_ref="seed-paired"
    )
    assert candidate["status"] == "candidate_only"
    assert candidate["t_calibrated"] is False
    assert candidate["adopted"] is False
    assert candidate["v3"] == "not_evaluated"
    profile = next(
        item
        for item in candidate["profile_candidate"]["profiles"]
        if item["metric"] == "wns_ns"
    )
    assert profile["T_low"] == 0.1
    assert profile["T_high"] == 0.11
    assert profile["status"] == "candidate_only"
    assert profile["n_runs"] == 11


def test_calibrate_cli_writes_json_without_adopting_t(tmp_path, capsys):
    first = tmp_path / "run.json"
    second = tmp_path / "run2.json"
    first.write_text(json.dumps(METRICS), encoding="utf-8")
    second.write_text(json.dumps(METRICS), encoding="utf-8")
    output = tmp_path / "noise.json"
    code = calibrate_main(
        [
            "--design",
            "uart_apb",
            "--pdk",
            "sky130a",
            "--output",
            str(output),
            str(first),
            str(second),
        ]
    )
    assert code == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["t_calibrated"] is False
    assert report["v3"] == "not_evaluated"
    assert report["status"] == "uncalibrated"


def test_r2_sentinel_pass_fail_and_unevaluated():
    passed = compare_r2(METRICS, METRICS)
    assert passed["status"] == "pass"
    assert passed["metrics"] == {
        "area_um2": 1234.5,
        "wns_ns": 0.125,
        "drc_violations": 0,
    }
    failed = compare_r2(METRICS, {**METRICS, "wns_ns": 0.2})
    assert failed["status"] == "fail"
    assert failed["mismatches"]["wns_ns"]["reproduced"] == 0.2
    missing = compare_r2(METRICS, {"area_um2": 1234.5})
    assert missing["status"] == "unevaluated"
    assert set(missing["missing"]) == {"wns_ns", "drc_violations"}


def test_r2_sentinel_reports_r4_only_as_observation(tmp_path):
    same = tmp_path / "same.gds"
    same.write_bytes(b"timestamp-a")
    different = tmp_path / "different.gds"
    different.write_bytes(b"timestamp-b")
    equal_report = build_sentinel_report(
        METRICS,
        METRICS,
        gds_original=same,
        gds_reproduced=same,
    )
    assert equal_report["status"] == "pass"
    assert equal_report["r4_observation"]["status"] == "observed"
    assert equal_report["r4_observation"]["equal"] is True
    assert equal_report["r4_observation"]["original_sha256"]
    assert equal_report["t_calibrated"] is False
    assert equal_report["v3"] == "not_passed"
    assert equal_report["r3"]["status"] == "not_evaluated"

    different_report = build_sentinel_report(
        METRICS,
        METRICS,
        gds_original=same,
        gds_reproduced=different,
    )
    assert different_report["r4_observation"]["equal"] is False
    assert different_report["r4_observation"]["status"] == "observed"


def test_r2_sentinel_cli_exit_codes(tmp_path):
    original = tmp_path / "original.json"
    same = tmp_path / "same.json"
    bad = tmp_path / "bad.json"
    original.write_text(json.dumps(METRICS), encoding="utf-8")
    same.write_text(json.dumps(METRICS), encoding="utf-8")
    bad.write_text(json.dumps({**METRICS, "drc_violations": 1}), encoding="utf-8")
    output = tmp_path / "sentinel.json"
    assert (
        sentinel_main(
            [
                "--original",
                str(original),
                "--reproduced",
                str(same),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert json.loads(output.read_text(encoding="utf-8"))["r2"]["status"] == "pass"
    assert (
        sentinel_main(
            ["--original", str(original), "--reproduced", str(bad)]
        )
        == 1
    )
