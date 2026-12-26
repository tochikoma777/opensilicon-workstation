"""Stage 7 RTL coverage collector: parser, FSM monitor, V1 evidence integration."""

from __future__ import annotations

import json
from pathlib import Path

from ci.run_rtl_coverage import (
    _inject_monitor,
    parse_fsm_output,
    parse_verilator_coverage,
)


def _coverage_line(fields: dict[str, str], hits: int) -> str:
    key = "".join(f"\x01{k}\x02{v}" for k, v in fields.items())
    return f"C '{key}' {hits}"


def test_parse_verilator_coverage_filters_rtl_and_combines_line_condition():
    lines = [
        _coverage_line({"f": "rtl/a.v", "l": "1", "t": "line"}, 3),
        _coverage_line({"f": "rtl/a.v", "l": "2", "t": "line"}, 0),
        _coverage_line({"f": "rtl/a.v", "l": "3", "t": "branch"}, 1),
        _coverage_line({"f": "rtl/a.v", "l": "4", "t": "expr"}, 1),
        _coverage_line({"f": "rtl/a.v", "l": "5", "t": "expr"}, 0),
        _coverage_line({"f": "rtl/a.v", "l": "6", "t": "toggle"}, 0),
        _coverage_line({"f": "tb/tb.v", "l": "1", "t": "line"}, 0),
    ]
    report = parse_verilator_coverage("\n".join(lines))
    assert report["raw_point_counts"]["line"] == {"total": 2, "covered": 1}
    assert report["line_percent"] == 50.0
    assert report["branch_percent"] == 100.0
    assert report["condition_percent"] == 50.0
    assert report["toggle_percent"] == 0.0
    # line+branch+expr: 3 covered / 5 total
    assert report["line_condition_percent"] == 60.0
    assert set(report["files"]) == {"rtl/a.v"}


def test_parse_fsm_output_and_inject_monitor():
    spec = {
        "design_id": "uart_apb",
        "fsms": [
            {
                "name": "rx_fsm",
                "scope": "dut.rx_engine",
                "state_signal": "state",
                "width": 2,
                "states": {"0": "IDLE", "1": "START", "2": "DATA", "3": "STOP"},
                "transitions": [[0, 1], [1, 2], [1, 0], [2, 3], [3, 0]],
            }
        ],
    }
    text = "OSW_FSM_COV 0 states=1111 transitions=11011\n"
    parsed = parse_fsm_output(text, spec)
    fsm = parsed["rx_fsm"]
    assert fsm["states_total"] == 4 and fsm["states_visited"] == 4
    assert fsm["state_percent"] == 100.0
    assert fsm["transitions_total"] == 5 and fsm["transitions_covered"] == 4
    assert fsm["transition_percent"] == 80.0

    tb = "module tb; integer errors = 0;\ninitial begin\nif (errors == 0) begin\nend\nendmodule\n"
    injected = _inject_monitor(tb, spec)
    assert "dut.rx_engine.state" in injected
    assert "OSW_FSM_COV 0 states=%b transitions=%b" in injected


def test_rtl_coverage_evidence_shape_and_v1_integration(tmp_path):
    from ci.v_checks import evaluate_v_checks

    # Build a minimal M0 bundle in tmp_path so the test does not depend on
    # ignored local evidence/ from a developer workspace.
    bundle = tmp_path / "evidence" / "m0-pass-r1-fixture"
    bundle.mkdir(parents=True)
    (bundle / "evidence.json").write_text(
        json.dumps(
            {
                "gds": {"pad_ring": False, "seal_ring": False},
                "drc": {"magic": 0, "klayout": 0, "antenna": 0},
                "lvs": {"netgen": "MATCH", "klayout": "not_enabled"},
                "sta": {"met": True},
                "xor": {"design__xor_difference__count": 0},
            }
        ),
        encoding="utf-8",
    )
    (bundle / "metrics.json").write_text("{}", encoding="utf-8")
    adapter_dir = tmp_path / "adapters" / "librelane"
    adapter_dir.mkdir(parents=True)
    (adapter_dir / "adapter.yaml").write_text("sandbox:\n  seccomp_profile: x\n", encoding="utf-8")
    evidence_dir = tmp_path / "evidence" / "stage-test"

    # Missing RTL coverage must not fall back to Python coverage.
    report = evaluate_v_checks(tmp_path, evidence_dir=evidence_dir)
    v1 = report["checks"]["V1"]
    assert v1["status"] == "not_passed"
    assert any("覆盖率" in reason for reason in v1["reasons"])

    coverage_dir = evidence_dir / "rtl-coverage"
    coverage_dir.mkdir(parents=True)
    (coverage_dir / "uart_apb.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "kind": "rtl_coverage",
                "design_id": "uart_apb",
                "status": "pass",
                "simulation_passed": True,
                "threshold_percent": 90.0,
                "coverage": {
                    "line_percent": 95.0,
                    "branch_percent": 91.0,
                    "condition_percent": 93.0,
                    "toggle_percent": 40.0,
                    "line_condition_percent": 92.0,
                },
                "fsm_coverage": {
                    "rx_engine_state": {"state_percent": 100.0, "transition_percent": 80.0}
                },
                "reasons": [],
            }
        ),
        encoding="utf-8",
    )
    # Even with passing coverage, V1 still requires KLayout LVS/pad ring; no coverage reason.
    report = evaluate_v_checks(tmp_path, evidence_dir=evidence_dir)
    v1 = report["checks"]["V1"]
    assert v1["evidence"]["coverage"]["line_condition_percent"] == 92.0
    assert not any("覆盖率" in reason for reason in v1["reasons"])
