"""M2 projections: diagnosis engine, Compare noise band, Layout v1."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ci.run_m2_evidence import run_evidence as run_m2_evidence
from orchestrator import EventStore, Orchestrator
from orchestrator.contracts import ContractError
from orchestrator.diagnostics import diagnose_failure
from web.backend.app import create_app
from web.backend.layout import (
    layout_projection,
    merge_layer_properties,
    normalize_drc_violation,
    parse_lyp,
)
from web.backend.projection import (
    compare_projection,
    diagnostics_projection,
)

from tests.test_m2_core import NOISE_PROFILE, Harness, make_manifest, new_store


def test_diagnosis_levels_log_tail_and_confirmation_and_noise_knowledge():
    logs = [{"message": f"line {index}", "level": "info", "run_seq": index} for index in range(70)]
    l1 = diagnose_failure(stage="S10", error="setup WNS -0.2ns", logs=logs, noise_profile=None)
    assert l1["level"] == "L1"
    assert l1["category"] == "sta_violation"
    assert len(l1["log_tail"]) == 50
    assert l1["log_tail"][0]["message"] == "line 20"
    assert all(action["requires_confirmation"] is True for action in l1["suggested_actions"])

    l2 = diagnose_failure(stage="S7", error="Exception: stderr from tool", noise_profile=None)
    assert l2["level"] == "L2"
    l3 = diagnose_failure(stage="S7", error="mystery failure xyz", noise_profile=None)
    assert l3["level"] == "L3"
    assert any(
        action["action"] == "request_ai_fix_suggestion"
        for action in l3["suggested_actions"]
    )
    assert all(
        action["requires_confirmation"] is True for action in l3["suggested_actions"]
    )

    within = diagnose_failure(
        stage="S10",
        error="WNS degraded",
        metrics=[
            {
                "metric": "wns_ns",
                "baseline": -0.1,
                "current": -0.11,
                "threshold": 0.0,
            }
        ],
        noise_profile=NOISE_PROFILE,
    )
    assert within["summary"] == "差异在噪声阈值内，不构成回归"
    assert within["category"] == "noise_within_threshold"
    assert within["noise_context"]["within_noise"] is True
    assert within["noise_context"]["T_source"]["n_runs"] == 11
    assert within["noise_context"]["T_source"]["seed_set_ref"] == "seed-1"
    assert within["suggested_actions"][0]["id"] == "no_fix_within_noise"

    uncalibrated = diagnose_failure(
        stage="S10",
        error="WNS degraded",
        metrics=[
            {"metric": "wns_ns", "baseline": -0.1, "current": -0.2, "threshold": 0.0}
        ],
        noise_profile=None,
    )
    assert uncalibrated["noise_context"]["within_noise"] is False
    assert uncalibrated["noise_context"]["T_source"]["calibrated"] is False
    assert uncalibrated["criteria"][0]["result"] == "unevaluated"


def test_record_diagnosis_event_and_projection(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-diag")
        h.create_and_start()
        h.advance_to("S2", target_status="FAILED")
        h.cmd("record_noise_profile", {"noise_profile": NOISE_PROFILE})
        result = h.cmd(
            "record_diagnosis",
            {
                "node_id": "S2",
                "error": "lint error: width mismatch",
                "metrics": [
                    {
                        "metric": "wns_ns",
                        "baseline": -0.1,
                        "current": -0.11,
                        "threshold": 0.0,
                    }
                ],
            },
        )
        assert result["events"][0]["type"] == "DiagnosisCompleted"
        state = orch.replay("run-diag")
        assert len(state.diagnoses) == 1
        projection = diagnostics_projection(store, "run-diag")
        assert len(projection["diagnoses"]) == 1
        diagnosis = projection["diagnoses"][0]
        assert diagnosis["recorded"] is True
        assert diagnosis["stage"] == "S2"
        assert diagnosis["noise_context"]["within_noise"] is True
        assert projection["failed_stages"] == ["S2"]
        assert any(
            action["requires_confirmation"] is True
            for action in diagnosis["suggested_actions"]
        )

    with new_store(tmp_path / "auto") as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-diag-auto")
        h.create_and_start()
        h.advance_to("S10", target_status="FAILED")
        projection = diagnostics_projection(store, "run-diag-auto")
        assert len(projection["diagnoses"]) == 1
        auto = projection["diagnoses"][0]
        assert auto["recorded"] is False
        assert auto["stage"] == "S10"
        assert auto["level"] == "L1"


def _prepare_metrics_run(tmp_path: Path, run_id: str, *, rule_set: str = "default"):
    store = new_store(tmp_path)
    orch = Orchestrator(store)
    manifest = make_manifest(run_id)
    if rule_set != "default":
        manifest = deepcopy(manifest)
        manifest["input_snapshot"]["resolved_config"]["rule_set"] = rule_set
        from orchestrator.contracts import create_manifest

        # Recreate digest-consistent manifest with modified resolved_config.
        from tests.test_m2_core import make_manifest as base_make_manifest

        base = base_make_manifest(run_id)
        snapshot = deepcopy(base["input_snapshot"])
        snapshot["resolved_config"]["rule_set"] = rule_set
        manifest = create_manifest(
            {
                "run_id": run_id,
                "input_snapshot": snapshot,
                "parent_run_id": None,
                "retry_of": None,
                "approvals": [],
                "reproduce_command": f"osw reproduce {run_id}",
                "created_at": "2026-12-21T00:00:00Z",
            }
        )
    h = Harness(orch, run_id)
    h.cmd(
        "create_run",
        {
            "manifest": manifest,
            "skipped_nodes": [
                {"node_id": node, "reason": "test skip"}
                for node in ("S0", "S1", "S2'", "S5b")
            ],
        },
    )
    h.cmd("start_run")
    return store, orch, h


def test_compare_cross_run_noise_band_and_markdown(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h_a = Harness(orch, "run-a")
        h_a.create_and_start()
        h_a.cmd("record_noise_profile", {"noise_profile": NOISE_PROFILE})
        h_a.approve("G1")
        h_a.approve("G2")
        h_a.execute_stage(
            "S2",
            "SUCCEEDED",
            {"metrics": {"wns_ns": 0.1, "area_um2": 1000.0}, "exit_code": 0},
        )
        # second run in same store
        h_b = Harness(orch, "run-b")
        h_b.create_and_start()
        h_b.approve("G1")
        h_b.approve("G2")
        h_b.execute_stage(
            "S2",
            "SUCCEEDED",
            {"metrics": {"wns_ns": 0.11, "area_um2": 1100.0}, "exit_code": 0},
        )
        report = compare_projection(store, "run-a", other_run_id="run-b")
        assert report["mode"] == "cross_run"
        assert report["comparable"] is True
        assert report["T_calibrated"] is True
        assert report["better_worse_allowed"] is True
        metrics = {item["metric"]: item for item in report["metrics"]}
        assert metrics["wns_ns"]["result"] == "within_noise"
        assert metrics["wns_ns"]["class"] == "noise"
        assert metrics["wns_ns"]["display_verdict"] == "noise"
        assert metrics["wns_ns"]["comparison_allowed"] is False
        assert metrics["area_um2"]["class"] == "clear"
        assert metrics["area_um2"]["display_verdict"] == "degraded"
        assert metrics["area_um2"]["comparison_allowed"] is True
        assert "T_calibrated: true" in report["markdown"]
        assert "| noise | noise | false |" in report["markdown"]

        h_c = Harness(orch, "run-c", skipped={"S0", "S1", "S2'", "S5b"})
        # no NoiseProfile recorded in run-c; uncalibrated comparison
        h_c.create_and_start()
        h_c.approve("G1")
        h_c.approve("G2")
        h_c.execute_stage(
            "S2",
            "SUCCEEDED",
            {"metrics": {"wns_ns": 0.2, "area_um2": 1000.0}, "exit_code": 0},
        )
        uncal = compare_projection(store, "run-c", other_run_id="run-b")
        assert uncal["T_calibrated"] is False
        assert uncal["better_worse_allowed"] is False
        assert "优于" in uncal["forbidden_verdicts"]
        for item in uncal["metrics"]:
            assert item["result"] == "unevaluated"
            assert item["display_verdict"] == "unevaluated"
        assert "T 未标定" in uncal["markdown"]


def test_compare_cross_attempt_and_incomparable_keys(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-attempts")
        h.create_and_start()
        h.cmd("record_noise_profile", {"noise_profile": NOISE_PROFILE})
        h.approve("G1")
        h.approve("G2")
        h.execute_stage(
            "S2",
            "SUCCEEDED",
            {"metrics": {"wns_ns": 0.1}, "exit_code": 0},
        )
        h.cmd("invalidate_node", {"node_id": "S2", "reason": "retry attempt"})
        h.execute_stage(
            "S2",
            "SUCCEEDED",
            {"metrics": {"wns_ns": 0.14}, "exit_code": 0},
        )
        report = compare_projection(store, "run-attempts")
        assert report["mode"] == "cross_attempt"
        assert report["stage"] == "S2"
        assert [row["attempt"] for row in report["attempts"]] == [1, 2]
        wns = report["metrics"][0]
        assert wns["metric"] == "wns_ns"
        assert wns["class"] == "clear"
        assert wns["display_verdict"] == "improved"

        store2, orch2, h2 = _prepare_metrics_run(tmp_path / "rule", "run-rule", rule_set="alt")
        with store2:
            h3 = Harness(orch2, "run-rule-b")
            h3.create_and_start()
            h3.approve("G1")
            h3.approve("G2")
            h3.execute_stage(
                "S2",
                "SUCCEEDED",
                {"metrics": {"wns_ns": 0.12}, "exit_code": 0},
            )
            incomparable = compare_projection(store2, "run-rule", other_run_id="run-rule-b")
            assert incomparable["comparable"] is False
            assert incomparable["better_worse_allowed"] is False
            assert incomparable["comparability"]["baseline"]["rule_set"] == "alt"
            for item in incomparable["metrics"]:
                assert item["result"] == "unevaluated"
            assert "不可比" in incomparable["markdown"]


def test_layout_projection_and_lyp_and_pixel_rejection(tmp_path):
    inline_lyp = """<?xml version="1.0" encoding="utf-8"?>
<layer-properties>
  <properties>
    <frame-color>#111111</frame-color>
    <fill-color>#222222</fill-color>
    <visible>true</visible>
    <transparent>false</transparent>
    <name>met1.drawing - 68/20</name>
    <source>68/20@1</source>
  </properties>
</layer-properties>
"""
    parsed = parse_lyp(inline_lyp, origin="pdk")
    assert len(parsed) == 1
    assert parsed[0]["layer"] == 68 and parsed[0]["datatype"] == 20
    project = parse_lyp(
        inline_lyp.replace("#111111", "#ff0000"), origin="project"
    )
    session = [{"key": "68/20", "fill_color": "#00ff00", "origin": "session"}]
    merged = merge_layer_properties(parsed, project_layers=project, session_layers=session)
    assert merged[0]["origin"] == "session"
    assert merged[0]["fill_color"] == "#00ff00"
    assert merged[0]["overridden"] is True
    assert merged[0]["overridden_origins"] == ["pdk", "project"]

    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-layout")
        h.create_and_start()
        h.approve("G1")
        h.approve("G2")
        h.execute_stage(
            "S2",
            "SUCCEEDED",
            {
                "artifacts": [
                    {
                        "kind": "gds",
                        "uri": "objects/gds/uart.gds",
                        "sha256": "b" * 64,
                        "geometry_digest": "geo-digest-001",
                        "size": 1234,
                        "producer": "S14",
                    }
                ],
                "drc": {
                    "violations": [
                        {
                            "rule_id": "met1.space",
                            "severity": "error",
                            "layer": "68/20",
                            "cell_path": "uart_top/uart_tx",
                            "geometry": {
                                "type": "bbox",
                                "x_min": 1.0,
                                "y_min": 2.0,
                                "x_max": 3.0,
                                "y_max": 4.0,
                                "unit": "um",
                            },
                            "message": "spacing violation",
                            "tool": "klayout",
                            "checksum": "abc123",
                        }
                    ]
                },
                "netlist": {
                    "cells": [
                        {
                            "name": "uart_tx",
                            "module": "uart_tx",
                            "ports": ["clk", "rst_n", "tx"],
                            "instances": ["u0"],
                            "rtl_ref": "demo/uart_apb/rtl/uart_tx.v",
                        }
                    ]
                },
                "metrics": {"drc_violations": 1},
            },
        )
        projection = layout_projection(
            store,
            "run-layout",
            project_lyp=inline_lyp.replace("#111111", "#ff0000"),
            session_layers=[{"key": "68/20", "fill_color": "#00ff00", "origin": "session"}],
        )
        assert projection["status"] == "ready"
        assert projection["geometry_digest"] == "geo-digest-001"
        assert projection["tile_plan"]["cache_key"] == "geo-digest-001"
        assert projection["tile_plan"]["lazy"] is True
        assert projection["tile_plan"]["status"] == "lazy_pending"
        assert projection["renderer"]["authority"] == "klayout-server"
        assert projection["renderer"]["wasm"]["authoritative"] is False
        assert projection["coordinate_policy"]["unit"] == "um"
        assert projection["drc"]["count"] == 1
        violation = projection["drc"]["violations"][0]
        assert violation["geometry"]["unit"] == "um"
        assert violation["geometry"]["x_min"] == 1.0
        assert projection["drc"]["grouped_by_rule"]["met1.space"][0]["rule_id"] == "met1.space"
        assert projection["netlist"]["cross_reference_ready"] is True
        assert projection["netlist"]["cells"][0]["module"] == "uart_tx"
        layer_68 = next(
            item for item in projection["layers"] if item["key"] == "68/20"
        )
        assert layer_68["fill_color"] == "#00ff00"

        with pytest.raises(ContractError) as excinfo:
            normalize_drc_violation(
                {
                    "rule_id": "met1.space",
                    "layer": "68/20",
                    "geometry": {"type": "bbox", "x_min": 1, "y_min": 2, "x_max": 3, "y_max": 4, "px": 10},
                },
                run_id="run-layout",
            )
        assert excinfo.value.code == "PIXEL_COORDINATE_FORBIDDEN"


def test_m2_api_endpoints_compare_diagnostics_layout(tmp_path):
    db_path = tmp_path / "events.sqlite3"
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-api")
        h.create_and_start()
        h.cmd("record_noise_profile", {"noise_profile": NOISE_PROFILE})
        h.approve("G1")
        h.approve("G2")
        h.execute_stage(
            "S2",
            "FAILED",
            {
                "metrics": {"wns_ns": -0.2, "area_um2": 1000.0},
                "artifacts": [
                    {
                        "kind": "gds",
                        "uri": "objects/gds/api.gds",
                        "sha256": "c" * 64,
                        "geometry_digest": "geo-api-001",
                    }
                ],
            },
        )
    app = create_app(db_path)
    client = TestClient(app)
    compare_response = client.get("/api/v1/runs/run-api/compare")
    assert compare_response.status_code == 200
    assert compare_response.json()["mode"] == "cross_attempt" or compare_response.json()["mode"] == "none"
    markdown_response = client.get("/api/v1/runs/run-api/compare?format=markdown")
    assert markdown_response.status_code == 200
    assert markdown_response.headers["content-type"].startswith("text/markdown")
    diagnostics_response = client.get("/api/v1/runs/run-api/diagnostics")
    assert diagnostics_response.status_code == 200
    diagnostics = diagnostics_response.json()
    assert diagnostics["diagnoses"]
    layout_response = client.get("/api/v1/runs/run-api/layout")
    assert layout_response.status_code == 200
    layout = layout_response.json()
    assert layout["geometry_digest"] == "geo-api-001"
    assert layout["tile_plan"]["cache_key"] == "geo-api-001"


def test_m2_evidence_generator_writes_non_empty_artifacts(tmp_path):
    summary = run_m2_evidence(
        run_id="m2-test-001",
        db_path=tmp_path / "events.sqlite3",
        workspace=tmp_path / "workspace",
        output_dir=tmp_path / "out",
    )
    assert summary["events_non_empty"] is True
    assert summary["event_count"] > 0
    expected_types = {
        "FixLoopIterationStarted",
        "BackEdgeTriggered",
        "NoiseSuppressed",
        "NoiseProfileUpdated",
        "DiagnosisCompleted",
        "CriterionEvaluated",
    }
    assert expected_types.issubset(set(summary["event_types"]))
    assert summary["fix_loop"]["noise_suppressed_count"] == 1
    assert summary["fix_loop"]["s9_attempts"] == 2
    assert summary["diagnosis"]["latest_summary"] == "差异在噪声阈值内，不构成回归"
    assert summary["compare"]["mode"] == "cross_attempt"
    assert summary["layout"]["cache_key"] == "m2-geo-001"
    assert summary["formal"]["checkpoints"]["S2'"]["display_as_pass"] is False
    assert summary["v3_status"] == "not_passed"
    for name in (
        "evidence.json",
        "events.json",
        "flow.json",
        "noise.json",
        "fix_loop.json",
        "diagnostics.json",
        "layout.json",
        "compare.json",
        "compare.md",
        "formal.json",
    ):
        path = tmp_path / "out" / name
        assert path.is_file() and path.read_text(encoding="utf-8").strip()
