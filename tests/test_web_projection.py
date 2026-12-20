"""Backend projections: Flow, Logs replay, Artifacts, WS/SSE fallback."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from fastapi.testclient import TestClient

from orchestrator import EventStore, Orchestrator
from orchestrator.contracts import create_event
from web.backend.app import create_app

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "orchestrator/golden/manifest.golden.json"
RUN_ID = "run-golden-001"


def build_projected_run(tmp_path: Path) -> tuple[Path, dict]:
    db_path = tmp_path / "events.sqlite3"
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        counter = 0

        def handle(command, payload, actor="system"):
            nonlocal counter
            counter += 1
            return orch.handle(
                command,
                run_id=RUN_ID,
                payload=payload,
                idempotency_key=f"test-{counter}",
                actor=actor,
            )

        handle(
            "create_run",
            {
                "manifest": manifest,
                "skipped_nodes": [
                    {"node_id": "S0", "reason": "manual spec"},
                    {"node_id": "S1", "reason": "manual RTL"},
                    {"node_id": "S2'", "reason": "optional"},
                    {"node_id": "S5b", "reason": "optional"},
                ],
            },
        )
        handle("start_run", {})
        for gate in ("G1", "G2"):
            handle("open_gate", {"node_id": gate})
            state = orch.replay(RUN_ID)
            handle(
                "submit_review",
                {"gate": gate, "decision": "approve", **state.binding},
                actor="ci-bot",
            )
        handle("schedule_node", {"node_id": "S2"})
        handle("start_node", {"node_id": "S2"})
        handle("record_intent", {"node_id": "S2", "intent": {"command": "librelane"}})
        progress_seq = store.latest_seq(RUN_ID) + 1
        store.append_event(
            create_event(
                event_id="evt-progress-s2",
                run_id=RUN_ID,
                run_seq=progress_seq,
                node_id="S2",
                ts="2026-12-20T00:10:00Z",
                actor="librelane",
                event_type="NodeProgress",
                payload={
                    "level": "warning",
                    "message": "lint warning sample",
                    "anchor": "Yosys.Synthesis",
                    "percent": 50,
                },
                trace_id="trace-test",
            )
        )
        handle(
            "record_result",
            {
                "node_id": "S2",
                "status": "SUCCEEDED",
                "result": {
                    "artifacts": [
                        {
                            "kind": "gds",
                            "uri": "runs/demo/uart_top.gds",
                            "sha256": "c" * 64,
                            "geometry_digest": "geom-demo",
                            "size": 2048,
                            "producer": "librelane",
                            "inputs": [],
                        }
                    ]
                },
            },
        )
        artifact_seq = store.latest_seq(RUN_ID) + 1
        store.append_event(
            create_event(
                event_id="evt-artifact-report",
                run_id=RUN_ID,
                run_seq=artifact_seq,
                node_id="S2",
                ts="2026-12-20T00:10:01Z",
                actor="librelane",
                event_type="ArtifactPublished",
                payload={
                    "artifact": {
                        "kind": "report",
                        "uri": "runs/demo/lint.rpt",
                        "sha256": "d" * 64,
                        "size": 32,
                        "producer": "librelane",
                        "inputs": [],
                    }
                },
                trace_id="trace-test",
            )
        )
        boundary_seq = next(
            event["run_seq"]
            for event in store.list_events(RUN_ID)
            if event["type"] == "NodeStarted"
        )
        latest = store.latest_seq(RUN_ID)
    return db_path, {
        "progress_seq": progress_seq,
        "artifact_seq": artifact_seq,
        "boundary_seq": boundary_seq,
        "latest_seq": latest,
    }


def test_flow_projection_has_15_stage_5_gate_3_back_edges(tmp_path):
    db_path, meta = build_projected_run(tmp_path)
    with TestClient(create_app(db_path)) as client:
        response = client.get(f"/api/v1/runs/{RUN_ID}/flow")
    assert response.status_code == 200
    flow = response.json()
    stages = [node for node in flow["nodes"] if node["display_kind"] == "stage"]
    assert len(stages) == 15
    assert len([node for node in flow["nodes"] if node["kind"] == "gate"]) == 5
    assert len([node for node in flow["nodes"] if node["display_kind"] == "checkpoint"]) == 2
    assert len([node for node in flow["nodes"] if node["display_kind"] == "evidence"]) == 1
    assert len(flow["nodes"]) == 23
    assert len(flow["back_edges"]) == 3
    assert all(edge["enabled"] is False for edge in flow["back_edges"])
    assert len(flow["groups"]) == 3
    assert flow["latest_seq"] == meta["latest_seq"]
    by_id = {node["id"]: node for node in flow["nodes"]}
    assert by_id["S2"]["status"] == "SUCCEEDED"
    assert by_id["S2"]["attempt"] == 1
    assert by_id["S2"]["progress_anchor"]["anchor"] == "Yosys.Synthesis"
    assert by_id["S2'"]["parent_id"] == "S2"
    assert by_id["S15"]["display_kind"] == "evidence"


def test_logs_projection_replays_after_last_seq_and_attempt_boundaries(tmp_path):
    db_path, meta = build_projected_run(tmp_path)
    with TestClient(create_app(db_path)) as client:
        full = client.get(f"/api/v1/runs/{RUN_ID}/logs?last_seq=0")
        assert full.status_code == 200
        payload = full.json()
        assert payload["latest_seq"] == meta["latest_seq"]
        assert payload["last_seq"] == 0
        boundary = next(
            entry
            for entry in payload["entries"]
            if entry["kind"] == "attempt_boundary" and entry["node_id"] == "S2"
        )
        assert "attempt 1 开始" in boundary["message"]
        assert payload["attempt_bounds"][0]["attempt"] == 1
        warning = next(
            entry
            for entry in payload["entries"]
            if entry["message"] == "lint warning sample"
        )
        assert warning["level"] == "warning"
        assert warning["anchor"] == "Yosys.Synthesis"

        later = client.get(
            f"/api/v1/runs/{RUN_ID}/logs?last_seq={meta['boundary_seq']}"
        ).json()
        assert all(
            entry["run_seq"] > meta["boundary_seq"] for entry in later["entries"]
        )
        assert any(entry["run_seq"] == meta["progress_seq"] for entry in later["entries"])
        assert later["last_seq"] == meta["boundary_seq"]

        filtered = client.get(
            f"/api/v1/runs/{RUN_ID}/logs?level=warning&last_seq=0"
        ).json()
        assert [entry["message"] for entry in filtered["entries"] if entry["kind"] == "log"] == [
            "lint warning sample"
        ]


def test_artifacts_projection_exposes_sha256_and_geometry_digest(tmp_path):
    db_path, _meta = build_projected_run(tmp_path)
    with TestClient(create_app(db_path)) as client:
        response = client.get(f"/api/v1/runs/{RUN_ID}/artifacts")
        assert response.status_code == 200
        artifacts = response.json()["artifacts"]
    assert len(artifacts) == 2
    gds = next(item for item in artifacts if item["kind"] == "gds")
    assert gds["sha256"] == "c" * 64
    assert gds["geometry_digest"] == "geom-demo"
    report = next(item for item in artifacts if item["kind"] == "report")
    assert report["sha256"] == "d" * 64
    assert report["geometry_digest"] is None


def test_events_sse_and_ws_are_projection_only(tmp_path):
    db_path, meta = build_projected_run(tmp_path)
    with EventStore(db_path) as store:
        before = len(store.list_events(RUN_ID))
    app = create_app(db_path)
    with TestClient(app) as client:
        events = client.get(
            f"/api/v1/runs/{RUN_ID}/events?last_seq={meta['boundary_seq']}"
        ).json()
        assert all(
            event["run_seq"] > meta["boundary_seq"] for event in events["events"]
        )
        assert events["latest_seq"] == meta["latest_seq"]

        sse = client.get(
            f"/api/v1/runs/{RUN_ID}/stream?last_seq={meta['boundary_seq']}"
        )
        assert sse.status_code == 200
        assert sse.headers["content-type"].startswith("text/event-stream")
        assert "event: run_event" in sse.text
        assert f"id: {meta['boundary_seq']}" not in sse.text

        with client.websocket_connect(
            f"/ws/runs/{RUN_ID}?last_seq={meta['boundary_seq']}"
        ) as websocket:
            replay = websocket.receive_json()
            assert replay["type"] == "replay"
            assert replay["last_seq"] == meta["boundary_seq"]
            assert replay["latest_seq"] == meta["latest_seq"]
            assert all(
                event["run_seq"] > meta["boundary_seq"] for event in replay["events"]
            )

        missing = client.get("/api/v1/runs/missing-run/flow")
        assert missing.status_code == 404
        assert missing.json()["code"] == "RUN_NOT_FOUND"
        assert client.get("/health").json() == {"status": "ok"}
    with EventStore(db_path) as store:
        after = len(store.list_events(RUN_ID))
    assert after == before
