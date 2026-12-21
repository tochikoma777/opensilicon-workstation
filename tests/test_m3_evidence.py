"""M3 Evidence screen projection, offline export and traceability matrix."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from ci.offline_bundle import verify_evidence_bundle, verify_offline_package
from orchestrator import EventStore, Orchestrator
from web.backend.app import create_app
from web.backend.evidence import (
    evidence_projection,
    export_evidence_package,
    traceability_projection,
)

from tests.test_m2_core import Harness, new_store


def test_evidence_projection_four_part_cards_and_ci_bot_visible(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-evidence")
        h.create_and_start()
        h.approve("G1")
        projection = evidence_projection(store, "run-evidence")
        assert projection["truth_source"] == "append-only events table"
        assert projection["ui_is_truth"] is False
        assert projection["failed_run_exportable"] is True
        assert projection["export_allowed"] is True
        assert projection["publishable"] is False
        assert projection["publish_blockers"]
        assert any("V1~V8" in item for item in projection["publish_blockers"])
        assert projection["actor_ci_bot_visible"] is True
        assert projection["ci_bot_approvals"][0]["label"] == "CI 自动批准 (ci-bot)"
        assert projection["ci_bot_approvals"][0]["visible"] is True
        assert projection["badges"]["display"] == {"S": "—", "R": "—"}
        assert "未获得 + 原因" in projection["badges"]["note"]
        assert projection["claims"]
        for claim in projection["claims"]:
            for field in ("statement", "basis", "verification", "boundary", "evidence_refs"):
                assert field in claim
            assert claim["evidence_refs"]
            assert "run_seq" in claim["evidence_refs"][0]


def test_evidence_export_failed_run_offline_verifiable_and_immutable(tmp_path):
    db_path = tmp_path / "events.sqlite3"
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-failed")
        h.create_and_start()
        h.advance_to("S2", target_status="FAILED")
        output_root = tmp_path / "exports"
        exported = export_evidence_package(store, "run-failed", output_root)
        assert exported["export_allowed"] is True
        assert exported["publishable"] is False
        assert exported["failed_run_exportable"] is True
        assert exported["offline_ready"] is True
        assert any("S2" in item for item in exported["publish_blockers"])
        bundle_dir = Path(exported["bundle_dir"])
        verified = verify_evidence_bundle(bundle_dir)
        assert verified["status"] == "pass", verified["issues"]
        package_verified = verify_offline_package(exported["package"])
        assert package_verified["status"] == "pass", package_verified["issues"]
        try:
            export_evidence_package(store, "run-failed", output_root)
        except FileExistsError:
            pass
        else:
            raise AssertionError("export must refuse overwrite")


def test_evidence_rest_api_get_and_post_export(tmp_path):
    db_path = tmp_path / "events.sqlite3"
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-api")
        h.create_and_start()
        h.advance_to("S3", target_status="FAILED")
    client = TestClient(create_app(db_path, evidence_dir=tmp_path / "exports"))
    response = client.get("/api/v1/runs/run-api/evidence")
    assert response.status_code == 200
    payload = response.json()
    assert payload["run_id"] == "run-api"
    assert payload["publishable"] is False
    exported = client.post("/api/v1/runs/run-api/evidence/export")
    assert exported.status_code == 200
    result = exported.json()
    assert result["offline_ready"] is True
    assert Path(result["package"]).is_file()
    assert client.get("/api/v1/runs/missing/evidence").status_code == 404


def test_traceability_projection_reports_both_gap_directions(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-trace", skipped={"S5b"})
        h.create_and_start()
        h.execute_stage(
            "S0",
            "SUCCEEDED",
            {
                "trace_matrix": [
                    {
                        "requirement_id": "REQ-1",
                        "requirement_text": "UART 115200",
                        "test_id": "T-1",
                        "test_result": "pass",
                        "version_digest": "rev-1",
                    }
                ],
                "requirements": [
                    {"id": "REQ-1", "text": "UART 115200", "version_digest": "rev-1"},
                    {"id": "REQ-2", "text": "APB 接口", "version_digest": "rev-1"},
                ],
                "tests": [
                    {"id": "T-1", "result": "pass"},
                    {"id": "T-2", "result": "pass"},
                ],
                "waivers": [{"target": "coverage", "reason": "reviewed"}],
            },
        )
        projection = traceability_projection(store, "run-trace")
        assert projection["edges"]
        assert projection["gaps"]["requirements_without_tests"] == ["REQ-2"]
        assert projection["gaps"]["tests_without_requirements"] == ["T-2"]
        assert "REQ-1" in projection["exports"]["csv"]
        assert projection["waivers"]
        assert projection["ui_is_truth"] is False
        assert projection["coverage_note"]


def test_traceability_empty_state_is_honest(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-trace-empty")
        h.create_and_start()
        projection = traceability_projection(store, "run-trace-empty")
        assert projection["edges"] == []
        assert "未获得 + 原因" in projection["empty_reason"]


def test_demo_traceability_builder_derives_real_edges_and_coverage_boundary(tmp_path):
    from ci.traceability_demo import build_demo_traceability
    from orchestrator import EventStore, Orchestrator
    from tests.test_m2_core import Harness, new_store

    data = build_demo_traceability()
    assert data["trace_meta"]["missing_checks"] == []
    assert len(data["requirements"]) >= 8
    if data["trace_meta"]["m0_evidence_bundle"] is None:
        import pytest

        pytest.skip("M0 evidence bundle is local (evidence/ ignored) and not present")
    assert data["trace_meta"]["sim_passed"] is True
    assert "line/cond" in data["trace_meta"]["coverage_boundary"]
    assert any(
        test["id"] == "COV-VCD-TOGGLE" and "explanation" in test
        for test in data["tests"]
    )
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-trace-builder", skipped={"S5b"})
        h.create_and_start()
        h.execute_stage("S0", "SUCCEEDED", data)
        projection = traceability_projection(store, "run-trace-builder")
        assert projection["edges"]
        assert projection["gaps"]["requirements_without_tests"] == []
        assert projection["gaps"]["tests_without_requirements"] == []
        assert projection["trace_meta"]["sim_passed"] is True
