"""M2 minimal E2E path: real evidence run replayed through REST projections."""

from __future__ import annotations

from fastapi.testclient import TestClient

from ci.run_m2_evidence import run_evidence
from web.backend.app import create_app


def test_m2_e2e_evidence_replay_and_screen_projections(tmp_path):
    db_path = tmp_path / "events.sqlite3"
    summary = run_evidence(
        run_id="m2-e2e-001",
        db_path=db_path,
        workspace=tmp_path / "workspace",
        output_dir=tmp_path / "out",
    )
    app = create_app(db_path)
    client = TestClient(app)

    flow = client.get("/api/v1/runs/m2-e2e-001/flow")
    assert flow.status_code == 200
    flow_data = flow.json()
    assert flow_data["latest_seq"] == summary["flow_summary"]["latest_seq"]
    s9 = next(node for node in flow_data["nodes"] if node["id"] == "S9")
    assert s9["attempt"] == 2
    assert s9["status"] == "SUCCEEDED"

    logs = client.get("/api/v1/runs/m2-e2e-001/logs?last_seq=0")
    assert logs.status_code == 200
    log_data = logs.json()
    assert log_data["entries"]
    latest = log_data["latest_seq"]
    tail = client.get(f"/api/v1/runs/m2-e2e-001/logs?last_seq={latest}")
    assert tail.status_code == 200
    assert tail.json()["entries"] == []
    assert tail.json()["has_more"] is False

    compare = client.get("/api/v1/runs/m2-e2e-001/compare?node_id=S9")
    assert compare.status_code == 200
    compare_data = compare.json()
    assert compare_data["mode"] == "cross_attempt"
    assert compare_data["T_calibrated"] is True
    assert compare_data["metrics"][0]["class"] == "noise"
    assert compare_data["metrics"][0]["comparison_allowed"] is False
    markdown = client.get("/api/v1/runs/m2-e2e-001/compare?node_id=S9&format=markdown")
    assert markdown.status_code == 200
    assert markdown.headers["content-type"].startswith("text/markdown")

    diagnostics = client.get("/api/v1/runs/m2-e2e-001/diagnostics")
    assert diagnostics.status_code == 200
    diagnosis_data = diagnostics.json()
    assert diagnosis_data["diagnoses"][0]["summary"] == "差异在噪声阈值内，不构成回归"
    assert diagnosis_data["suggested_actions_require_confirmation"] is True

    layout = client.get("/api/v1/runs/m2-e2e-001/layout")
    assert layout.status_code == 200
    layout_data = layout.json()
    assert layout_data["geometry_digest"] == "m2-geo-001"
    assert layout_data["tile_plan"]["cache_key"] == "m2-geo-001"
    assert layout_data["renderer"]["authority"] == "klayout-server"
    assert layout_data["coordinate_policy"]["unit"] == "um"

    artifacts = client.get("/api/v1/runs/m2-e2e-001/artifacts")
    assert artifacts.status_code == 200
    assert any(item["geometry_digest"] == "m2-geo-001" for item in artifacts.json()["artifacts"])

    # Restart app over the same SQLite DB to prove replay from append-only events.
    restarted = TestClient(create_app(db_path))
    assert restarted.get("/api/v1/runs/m2-e2e-001/flow").json()["latest_seq"] == flow_data["latest_seq"]
