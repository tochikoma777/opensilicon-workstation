"""Stage 9 UI API: run creation, gate open, review, and fixture execution."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from web.backend.app import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(
        tmp_path / "events.sqlite3",
        evidence_dir=tmp_path / "exports",
        workspace_dir=tmp_path / "ui",
    )
    return TestClient(app)


def test_create_start_validation_and_duplicate_run(tmp_path):
    with _client(tmp_path) as client:
        no_input = client.post("/api/v1/runs", json={})
        assert no_input.status_code == 400
        assert no_input.json()["code"] == "NO_INPUT"

        created = client.post(
            "/api/v1/runs",
            json={"run_id": "ui-create-1", "requirement": "UART 115200 APB 50MHz"},
        )
        assert created.status_code == 200
        payload = created.json()
        assert payload["run_id"] == "ui-create-1"
        assert payload["input_mapping"]["s0_mode"] == "generate"
        assert payload["input_mapping"]["s1_mode"] == "rtl_gen"
        assert payload["flow"]["started"] is False

        duplicate = client.post(
            "/api/v1/runs",
            json={"run_id": "ui-create-1", "requirement": "duplicate"},
        )
        assert duplicate.status_code == 400
        assert duplicate.json()["code"] == "RUN_ALREADY_EXISTS"

        early = client.post("/api/v1/runs/ui-create-1/stages/S0/execute", json={})
        assert early.status_code == 400
        assert early.json()["code"] == "RUN_NOT_STARTED"

        started = client.post("/api/v1/runs/ui-create-1/start")
        assert started.status_code == 200
        assert started.json()["flow"]["started"] is True
        again = client.post("/api/v1/runs/ui-create-1/start")
        assert again.status_code == 400
        assert again.json()["code"] == "RUN_ALREADY_STARTED"


def test_ui_fixture_run_reaches_evidence_and_exports(tmp_path):
    with _client(tmp_path) as client:
        assert client.post(
            "/api/v1/runs",
            json={"run_id": "ui-full-1", "requirement": "UART 115200 APB 50MHz"},
        ).status_code == 200
        assert client.post("/api/v1/runs/ui-full-1/start").status_code == 200
        # Gate cannot open before its predecessor succeeds.
        blocked = client.post("/api/v1/runs/ui-full-1/gates/G1/open")
        assert blocked.status_code == 400
        assert blocked.json()["code"] == "DEPENDENCIES_NOT_READY"

        flow = client.get("/api/v1/runs/ui-full-1/flow").json()
        order = [node["id"] for node in flow["nodes"]]
        for node_id in order:
            node = next(
                item
                for item in client.get("/api/v1/runs/ui-full-1/flow").json()["nodes"]
                if item["id"] == node_id
            )
            if node["status"] == "SKIPPED":
                continue
            if node["kind"] == "gate":
                opened = client.post(f"/api/v1/runs/ui-full-1/gates/{node_id}/open")
                assert opened.status_code == 200, opened.text
                binding = opened.json()["flow"]["binding"]
                decision = "request_changes" if node_id == "G2" else "approve"
                reviewed = client.post(
                    "/api/v1/runs/ui-full-1/reviews",
                    json={"gate": node_id, "decision": decision, **binding},
                )
                assert reviewed.status_code == 200, reviewed.text
                if node_id == "G2":
                    approved = client.post(
                        "/api/v1/runs/ui-full-1/reviews",
                        json={"gate": node_id, "decision": "approve", **binding},
                    )
                    assert approved.status_code == 200, approved.text
            else:
                executed = client.post(
                    f"/api/v1/runs/ui-full-1/stages/{node_id}/execute", json={}
                )
                assert executed.status_code == 200, executed.text

        flow = client.get("/api/v1/runs/ui-full-1/flow").json()
        assert flow["complete_succeeded"] is True
        statuses = {node["id"]: node["status"] for node in flow["nodes"]}
        assert statuses["S2'"] == "SKIPPED"
        assert statuses["S5b"] == "SKIPPED"
        assert statuses["S15"] == "SUCCEEDED"

        layout = client.get("/api/v1/runs/ui-full-1/layout").json()
        assert layout["status"] == "ready"
        assert layout["geometry_digest"].startswith("ui-fixture-geo-")
        evidence = client.get("/api/v1/runs/ui-full-1/evidence").json()
        assert evidence["badges"]["display"] == {"S": "S0", "R": "R1"}
        exported = client.post("/api/v1/runs/ui-full-1/evidence/export")
        assert exported.status_code == 200
        assert exported.json()["status"] == "pass"
        assert exported.json()["offline_ready"] is True
        assert client.get("/api/v1/runs").json()["runs"][0]["run_id"] == "ui-full-1"


def test_ui_fixture_failure_records_diagnosis(tmp_path):
    with _client(tmp_path) as client:
        assert client.post(
            "/api/v1/runs",
            json={"run_id": "ui-fail-1", "requirement": "UART 115200 APB 50MHz"},
        ).status_code == 200
        assert client.post("/api/v1/runs/ui-fail-1/start").status_code == 200
        flow = client.get("/api/v1/runs/ui-fail-1/flow").json()
        for node_id in [node["id"] for node in flow["nodes"]]:
            if node_id == "S10":
                failed = client.post(
                    "/api/v1/runs/ui-fail-1/stages/S10/execute",
                    json={"status": "FAILED", "error": "fixture injected setup WNS -0.2ns"},
                )
                assert failed.status_code == 200
                assert failed.json()["status"] == "FAILED"
                break
            node = next(
                item
                for item in client.get("/api/v1/runs/ui-fail-1/flow").json()["nodes"]
                if item["id"] == node_id
            )
            if node["status"] == "SKIPPED":
                continue
            if node["kind"] == "gate":
                opened = client.post(f"/api/v1/runs/ui-fail-1/gates/{node_id}/open")
                assert opened.status_code == 200, opened.text
                binding = opened.json()["flow"]["binding"]
                assert client.post(
                    "/api/v1/runs/ui-fail-1/reviews",
                    json={"gate": node_id, "decision": "approve", **binding},
                ).status_code == 200
            else:
                executed = client.post(
                    f"/api/v1/runs/ui-fail-1/stages/{node_id}/execute", json={}
                )
                assert executed.status_code == 200, executed.text
        diagnostics = client.get("/api/v1/runs/ui-fail-1/diagnostics").json()
        assert diagnostics["failed_stages"] == ["S10"]
        assert diagnostics["diagnoses"]
        assert diagnostics["suggested_actions_require_confirmation"] is True
        assert all(
            action["requires_confirmation"] is True
            for action in diagnostics["diagnoses"][0]["suggested_actions"]
        )
