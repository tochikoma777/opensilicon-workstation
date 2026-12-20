"""M1 review annotation, response pairing, and Agent activity projection tests."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agents import ContextItem, FixtureProvider, run_agent
from orchestrator import EventStore, Orchestrator
from orchestrator.contracts import ContractError, create_manifest
from orchestrator.reviews import normalize_annotation, normalize_annotations
from web.backend.app import create_app


def make_manifest(run_id: str) -> dict:
    return create_manifest(
        {
            "run_id": run_id,
            "input_snapshot": {
                "source_digests": [
                    {"path_or_uri": "demo/uart_apb/spec.md", "sha256": "a" * 64}
                ],
                "resolved_config": {"pdk": "sky130a", "threads": 1},
                "dag_revision": "dag-v1",
                "policy_revision": "policy-v1",
                "pdk": {"id": "sky130a", "digest": "volare-sky130a-golden"},
                "tools": [
                    {
                        "name": "librelane",
                        "version_commit": "golden-commit",
                        "image_digest": "sha256:golden",
                    }
                ],
                "environment": {
                    "threads": 1,
                    "cpu_arch": "x86_64",
                    "build": "container",
                    "seed_set": [1, 2],
                    "env_allowlist": [],
                },
                "llm": {"mode": "disabled"},
            },
            "parent_run_id": None,
            "retry_of": None,
            "approvals": [],
            "reproduce_command": f"osw reproduce {run_id}",
            "created_at": "2026-12-20T00:00:00Z",
        }
    )


def make_db(tmp_path: Path, run_id: str = "run-review") -> Path:
    db_path = tmp_path / "events.sqlite3"
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        orch.handle(
            "create_run",
            run_id=run_id,
            payload={
                "manifest": make_manifest(run_id),
                "skipped_nodes": [{"node_id": "S0", "reason": "manual spec"}],
            },
            idempotency_key="create",
        )
        orch.handle(
            "start_run",
            run_id=run_id,
            payload={},
            idempotency_key="start",
        )
        orch.handle(
            "open_gate",
            run_id=run_id,
            payload={"node_id": "G1"},
            idempotency_key="open-g1",
        )
    return db_path


def annotations_payload() -> list[dict[str, Any]]:
    return [
        {
            "id": "cmt-1",
            "artifact_ref": "run/s0/spec.md",
            "anchor": {"type": "line_range", "start": 10, "end": 12},
            "selected_text": "BAUD 0 按 434",
            "comment": "missing explicit reset state",
            "kind": "error",
            "created_by": "human",
        },
        {
            "id": "cmt-2",
            "artifact_ref": "run/s0/spec.md",
            "anchor": {"type": "line_range", "start": 20, "end": 22},
            "selected_text": "rx_cnt",
            "comment": "@agent 溢出计数器语义不对，应置 flag 并保持",
            "kind": "error",
            "created_by": "human",
        },
        {
            "id": "cmt-3",
            "artifact_ref": "run/s0/spec.md",
            "anchor": {"type": "node", "node_id": "S0"},
            "selected_text": "",
            "comment": "@agent 确认时钟域",
            "kind": "question",
            "created_by": "human",
        },
    ]


def test_annotation_validation_and_directive_extraction_sorting():
    with pytest.raises(ContractError) as caught:
        normalize_annotation(
            {
                "id": "x",
                "artifact_ref": "a",
                "anchor": {"type": "line_range", "start": 5, "end": 2},
                "comment": "bad",
            }
        )
    assert caught.value.code == "INVALID_ANNOTATION_ANCHOR"

    with pytest.raises(ContractError) as caught:
        normalize_annotation(
            {
                "id": "x",
                "artifact_ref": "../etc/passwd",
                "anchor": {"type": "node", "node_id": "S0"},
                "comment": "bad",
            }
        )
    assert caught.value.code == "INVALID_ANNOTATION_ANCHOR"

    from orchestrator.dag import default_dag

    dag = default_dag()
    with pytest.raises(ContractError) as caught:
        normalize_annotation(
            {
                "id": "x",
                "artifact_ref": "a",
                "anchor": {"type": "node", "node_id": "S999"},
                "comment": "bad",
            },
            dag=dag,
        )
    assert caught.value.code == "UNKNOWN_NODE"

    with pytest.raises(ContractError) as caught:
        normalize_annotations(annotations_payload() + [annotations_payload()[0]], dag=dag)
    assert caught.value.code == "DUPLICATE_ANNOTATION"


def test_review_api_pairs_directives_and_enforces_binding(tmp_path):
    db_path = make_db(tmp_path)
    app = create_app(db_path)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/runs/run-review/reviews",
            json={
                "gate": "G1",
                "decision": "request_changes",
                "comment": "please revise",
                "annotations": annotations_payload(),
                "agent_responses": [
                    {
                        "annotation_id": "cmt-2",
                        "status": "fixed",
                        "response": "已改为置 flag",
                    }
                ],
            },
            headers={"Idempotency-Key": "review-1"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["created"] is True
        review = body["review"]
        assert len(review["annotations"]) == 3
        assert len(review["agent_directives"]) == 2
        assert [item["annotation_id"] for item in review["agent_directives"]] == [
            "cmt-2",
            "cmt-3",
        ]
        assert review["unanswered_directives"] == ["cmt-3"]
        pair_two = next(
            pair
            for pair in review["pairs"]
            if pair["directive"]["annotation_id"] == "cmt-2"
        )
        assert pair_two["answered"] is True
        assert pair_two["response"]["status"] == "fixed"
        assert review["gates"]["G1"]["status"] == "CHANGES_REQUESTED"
        assert review["reviews"][-1]["decision"] == "request_changes"
        assert review["reviews"][-1]["binding"] == review["binding"]

        approve = client.post(
            "/api/v1/runs/run-review/reviews",
            json={
                "gate": "G1",
                "decision": "approve_with_concern",
                "comment": "ok with concern",
                "agent_responses": [
                    {
                        "annotation_id": "cmt-3",
                        "status": "needs_human",
                        "response": "时钟域需人工确认",
                    }
                ],
            },
            headers={"Idempotency-Key": "review-2"},
        )
        assert approve.status_code == 200
        approved = approve.json()["review"]
        assert approved["gates"]["G1"]["status"] == "SUCCEEDED"
        assert approved["unanswered_directives"] == []
        pair_three = next(
            pair
            for pair in approved["pairs"]
            if pair["directive"]["annotation_id"] == "cmt-3"
        )
        assert pair_three["response"]["status"] == "needs_human"

        # Revision drift expires the approval; old binding is rejected by API.
        with EventStore(db_path) as store:
            orch = Orchestrator(store)
            state = orch.replay("run-review")
            old_binding = dict(state.binding)
            orch.handle(
                "change_revision",
                run_id="run-review",
                payload={
                    **old_binding,
                    "dag_revision": "dag-v2",
                    "reason": "spec changed",
                },
                idempotency_key="change-rev",
            )
            orch.handle(
                "open_gate",
                run_id="run-review",
                payload={"node_id": "G1"},
                idempotency_key="reopen-g1",
            )
        expired = client.get("/api/v1/runs/run-review/review").json()
        assert expired["binding"]["dag_revision"] == "dag-v2"
        assert any(item["gate"] == "G1" for item in expired["approval_expired"])
        old_attempt = client.post(
            "/api/v1/runs/run-review/reviews",
            json={
                "gate": "G1",
                "decision": "approve",
                **old_binding,
            },
            headers={"Idempotency-Key": "review-old"},
        )
        assert old_attempt.status_code == 400
        assert old_attempt.json()["code"] == "APPROVAL_BINDING_MISMATCH"

        missing = client.get("/api/v1/runs/missing/review")
        assert missing.status_code == 404


def test_review_api_rejects_invalid_annotation_without_appending_events(tmp_path):
    db_path = make_db(tmp_path)
    with EventStore(db_path) as store:
        before = len(store.list_events("run-review"))
    with TestClient(create_app(db_path)) as client:
        bad = client.post(
            "/api/v1/runs/run-review/reviews",
            json={
                "gate": "G1",
                "decision": "comment",
                "annotations": [
                    {
                        "id": "bad",
                        "artifact_ref": "spec.md",
                        "anchor": {"type": "line_range", "start": 0, "end": 1},
                        "comment": "@agent x",
                    }
                ],
            },
        )
    assert bad.status_code == 400
    assert bad.json()["code"] == "INVALID_ANNOTATION_ANCHOR"
    with EventStore(db_path) as store:
        assert len(store.list_events("run-review")) == before


class _Unavailable:
    provider_name = "ollama"
    model = "missing"

    def probe(self) -> dict[str, Any]:
        return {"available": False}

    def generate(self, request):
        from agents.providers import ProviderUnavailable

        raise ProviderUnavailable("local ollama unavailable in test")


def test_agent_activity_api_projects_context_tools_tokens_and_degradation(tmp_path):
    db_path = make_db(tmp_path)
    with EventStore(db_path) as store:
        run_agent(
            "spec_review",
            store=store,
            run_id="run-review",
            stage="S0",
            provider=FixtureProvider(),
            inputs={"mode": "validate", "requirements": "req", "spec": "spec"},
            context_layers={
                "core": [ContextItem("spec", "s" * 40, key=True)],
                "reference": [ContextItem("ref", "r" * 800)],
                "history": [],
                "feedback": [],
            },
            budgets={"core": 100, "reference": 10, "history": 10, "feedback": 100},
            run_options={"temperature": 0.0, "seed": 3},
        )
        run_agent(
            "spec_review",
            store=store,
            run_id="run-review",
            stage="S0",
            provider=_Unavailable(),
            inputs={"mode": "validate", "requirements": "req", "spec": "spec"},
            run_options={"temperature": 0.0, "seed": 3},
        )
        before = len(store.list_events("run-review"))
    with TestClient(create_app(db_path)) as client:
        response = client.get("/api/v1/runs/run-review/agent")
    assert response.status_code == 200
    payload = response.json()
    assert payload["latest_seq"] == before
    assert len(payload["invocations"]) == 2
    statuses = [item["status"] for item in payload["invocations"]]
    assert statuses == ["succeeded", "degraded_manual"]
    first = payload["invocations"][0]
    assert first["provider"] == "fixture"
    assert first["temperature"] == 0.0
    assert first["seed"] == 3
    assert first["prompt_tokens"] > 0
    assert first["cost_est"] == 0.0
    assert payload["context_trims"]
    assert payload["schema_validations"][0]["valid"] is True
    summary = payload["summary"]
    assert summary["invocation_count"] == 2
    assert summary["succeeded_count"] == 1
    assert summary["degraded_count"] == 1
    assert summary["total_tokens"] == (
        summary["total_prompt_tokens"] + summary["total_completion_tokens"]
    )
    assert summary["total_tokens"] > 0
    assert summary["failures"][0]["reason"] == "local ollama unavailable in test"
    assert "0.0" in summary["cost_note"] or "cost_est=0.0" in summary["cost_note"]
    with EventStore(db_path) as store:
        assert len(store.list_events("run-review")) == before
