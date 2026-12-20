"""State machine, static DAG, command handler, and replay tests."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

from orchestrator import EventStore, Orchestrator, StageStatus, default_dag
from orchestrator.contracts import ContractError, create_manifest
from orchestrator.dag import Dag, NodeSpec
from orchestrator.states import ALLOWED_TRANSITIONS, can_transition


class Commands:
    def __init__(self, orch: Orchestrator):
        self.orch = orch
        self.counter = 0

    def __call__(
        self,
        command: str,
        run_id: str,
        payload: dict | None = None,
        *,
        key: str | None = None,
        actor: str = "system",
    ) -> dict:
        self.counter += 1
        return self.orch.handle(
            command,
            run_id=run_id,
            payload=payload or {},
            idempotency_key=key or f"key-{uuid4().hex}",
            actor=actor,
        )


def make_manifest(run_id: str) -> dict:
    return create_manifest(
        {
            "run_id": run_id,
            "input_snapshot": {
                "source_digests": [{"path_or_uri": "demo/uart_apb/spec.md", "sha256": "a" * 64}],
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


SKIPS = [
    {"node_id": "S0", "reason": "manual M0 spec"},
    {"node_id": "S1", "reason": "manual M0 reference RTL"},
    {"node_id": "S2'", "reason": "formal layer is optional in M0"},
    {"node_id": "S5b", "reason": "formal layer is optional in M0"},
]


def create_and_start(orch: Orchestrator, run_id: str = "run-1") -> Commands:
    commands = Commands(orch)
    commands(
        "create_run",
        run_id,
        {"manifest": make_manifest(run_id), "skipped_nodes": deepcopy(SKIPS)},
    )
    commands("start_run", run_id)
    return commands


def approve_gate(commands: Commands, orch: Orchestrator, run_id: str, gate: str) -> None:
    commands("open_gate", run_id, {"node_id": gate})
    state = orch.replay(run_id)
    commands(
        "submit_review",
        run_id,
        {"gate": gate, "decision": "approve", "comment": "golden approval", **state.binding},
        actor="ci-bot",
    )


def execute_stage(
    commands: Commands,
    orch: Orchestrator,
    run_id: str,
    node_id: str,
    status: str = "SUCCEEDED",
) -> None:
    commands("schedule_node", run_id, {"node_id": node_id})
    commands("start_node", run_id, {"node_id": node_id})
    commands("record_intent", run_id, {"node_id": node_id, "intent": {"command": "librelane"}})
    commands(
        "record_result",
        run_id,
        {"node_id": node_id, "status": status, "result": {"exit_code": 0}},
    )


def advance_to_running_stage(
    orch: Orchestrator, run_id: str, target: str
) -> tuple[Commands, str]:
    commands = create_and_start(orch, run_id)
    for node_id in orch.dag.topological_order:
        if node_id == target:
            break
        spec = orch.dag.node(node_id)
        if spec.kind == "gate":
            approve_gate(commands, orch, run_id, node_id)
        elif not spec.skippable:
            execute_stage(commands, orch, run_id, node_id)
    commands("schedule_node", run_id, {"node_id": target})
    started = commands("start_node", run_id, {"node_id": target})
    intent = commands(
        "record_intent",
        run_id,
        {"node_id": target, "intent": {"command": "librelane"}},
    )
    return commands, intent["events"][0]["event_id"]


def test_status_set_has_exactly_13_states_and_rejects_illegal_jump():
    assert {status.value for status in StageStatus} == {
        "PENDING",
        "RUNNING",
        "SUCCEEDED",
        "FAILED",
        "BLOCKED",
        "WAITING_REVIEW",
        "SKIPPED",
        "STALE",
        "INCONCLUSIVE",
        "EXPIRED",
        "PROPOSED",
        "IN_REVIEW",
        "CHANGES_REQUESTED",
    }
    assert set(ALLOWED_TRANSITIONS) == set(StageStatus)
    assert not can_transition(StageStatus.SUCCEEDED, StageStatus.RUNNING)
    assert not can_transition(StageStatus.SKIPPED, StageStatus.RUNNING)
    assert can_transition(StageStatus.RUNNING, StageStatus.SUCCEEDED)
    assert can_transition(StageStatus.SUCCEEDED, StageStatus.STALE)


def test_static_dag_is_acyclic_ordered_and_rejects_cycles():
    dag = default_dag()
    order = dag.topological_order
    assert order[0] == "S0" and order[-1] == "S15"
    for node_id in order:
        node = dag.node(node_id)
        assert all(order.index(dep) < order.index(node_id) for dep in node.depends_on)
    assert "S2'" in dag.downstream_closure("S2")
    assert "G4" in dag.downstream_closure("S2")
    with pytest.raises(ContractError) as caught:
        Dag(
            [
                NodeSpec("A", "A", "stage", ("B",)),
                NodeSpec("B", "B", "stage", ("A",)),
            ]
        )
    assert caught.value.code == "DAG_CYCLE"


def test_full_static_flow_replays_to_same_read_model(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        orch = Orchestrator(store)
        commands = create_and_start(orch)
        guard = 0
        while not orch.replay("run-1").complete_succeeded:
            guard += 1
            assert guard < 100
            state = orch.replay("run-1")
            ready = state.ready_nodes()
            assert ready
            node_id = ready[0]
            spec = orch.dag.node(node_id)
            if spec.kind == "gate":
                approve_gate(commands, orch, "run-1", node_id)
            else:
                execute_stage(commands, orch, "run-1", node_id)
        final = orch.replay("run-1")
        assert final.complete_succeeded
        assert final.nodes["G3"].approval["decision"] == "approve"
        events = store.list_events("run-1")
        assert [event["run_seq"] for event in events] == list(range(1, len(events) + 1))
        rebuilt = orch.replay("run-1")
        assert {key: value.status for key, value in rebuilt.nodes.items()} == {
            key: value.status for key, value in final.nodes.items()
        }


def test_command_idempotency_and_conflict(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        orch = Orchestrator(store)
        commands = Commands(orch)
        payload = {"manifest": make_manifest("run-1"), "skipped_nodes": deepcopy(SKIPS)}
        first = commands("create_run", "run-1", payload, key="create-once")
        count = len(store.list_events("run-1"))
        second = commands("create_run", "run-1", payload, key="create-once")
        assert first["created"] is True
        assert second["created"] is False
        assert second["events"] == first["events"]
        assert len(store.list_events("run-1")) == count
        with pytest.raises(ContractError) as caught:
            commands("start_run", "run-1", key="create-once")
        assert caught.value.code == "IDEMPOTENCY_CONFLICT"


def test_intent_before_result_and_crash_reconciliation(tmp_path):
    db_path = tmp_path / "events.sqlite3"
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        commands, intent_id = advance_to_running_stage(orch, "run-1", "S2")
        state = orch.replay("run-1")
        pending = state.pending_intents()
        assert [node.node_id for node in pending] == ["S2"]
        assert "S2" not in state.ready_nodes()
        with pytest.raises(ContractError) as caught:
            commands("record_intent", "run-1", {"node_id": "S2", "intent": {}})
        assert caught.value.code == "INTENT_ALREADY_PENDING"

    # Simulate a process restart against the same durable event log.
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        commands = Commands(orch)
        state = orch.replay("run-1")
        assert [node.node_id for node in state.pending_intents()] == ["S2"]
        with pytest.raises(ContractError) as caught:
            commands(
                "record_result",
                "run-1",
                {"node_id": "S2", "status": "SUCCEEDED", "intent_event_id": "evt-wrong"},
            )
        assert caught.value.code == "STALE_INTENT"
        events_before = len(store.list_events("run-1"))
        commands(
            "record_result",
            "run-1",
            {
                "node_id": "S2",
                "status": "SUCCEEDED",
                "intent_event_id": intent_id,
                "result": {"exit_code": 0},
            },
        )
        state = orch.replay("run-1")
        assert state.nodes["S2"].status == StageStatus.SUCCEEDED
        assert state.nodes["S2"].results[1]
        assert len(store.list_events("run-1")) == events_before + 1
        with pytest.raises(ContractError):
            commands(
                "record_result",
                "run-1",
                {"node_id": "S2", "status": "SUCCEEDED"},
            )


def test_inconclusive_result_does_not_unlock_downstream(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        orch = Orchestrator(store)
        commands, _ = advance_to_running_stage(orch, "run-1", "S2")
        commands(
            "record_result",
            "run-1",
            {"node_id": "S2", "status": "INCONCLUSIVE", "result": {}},
        )
        state = orch.replay("run-1")
        assert state.nodes["S2"].status == StageStatus.INCONCLUSIVE
        assert "S3" not in state.ready_nodes()
        assert not state.complete_succeeded


def test_stale_propagation_preserves_skipped_nodes_and_expires_approval(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        orch = Orchestrator(store)
        commands = create_and_start(orch)
        approve_gate(commands, orch, "run-1", "G1")
        approve_gate(commands, orch, "run-1", "G2")
        for node_id in ("S2", "S3", "S4"):
            execute_stage(commands, orch, "run-1", node_id)
        approve_gate(commands, orch, "run-1", "G3")
        execute_stage(commands, orch, "run-1", "S5")

        result = commands(
            "invalidate_node",
            "run-1",
            {"node_id": "S2", "reason": "S2 output corrected"},
        )
        state = result["state"]
        assert state.nodes["S2"].status == StageStatus.STALE
        assert state.nodes["S3"].status == StageStatus.STALE
        assert state.nodes["S4"].status == StageStatus.STALE
        assert state.nodes["S5"].status == StageStatus.STALE
        assert state.nodes["G3"].status == StageStatus.STALE
        assert state.nodes["G3"].approval is None
        assert state.nodes["G3"].approval_expired is True
        assert state.nodes["S0"].status == StageStatus.SKIPPED
        assert state.nodes["S2'"].status == StageStatus.SKIPPED
        assert state.nodes["G1"].status == StageStatus.SUCCEEDED
        assert any(event["type"] == "ApprovalExpired" for event in result["events"])

        commands("schedule_node", "run-1", {"node_id": "S2"})
        commands("start_node", "run-1", {"node_id": "S2"})
        assert orch.replay("run-1").nodes["S2"].attempt == 2


def test_revision_change_expires_all_approvals_and_rejects_old_binding(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        orch = Orchestrator(store)
        commands = create_and_start(orch)
        approve_gate(commands, orch, "run-1", "G1")
        old_binding = orch.replay("run-1").binding
        new_binding = {**old_binding, "dag_revision": "dag-v2"}
        result = commands(
            "change_revision",
            "run-1",
            {**new_binding, "reason": "DAG updated"},
        )
        state = result["state"]
        assert state.binding == new_binding
        assert state.nodes["G1"].status == StageStatus.STALE
        assert state.nodes["G1"].approval is None
        assert state.nodes["G1"].approval_expired is True
        assert state.nodes["G1"].stale_reason == "DAG updated"
        assert any(event["type"] == "ApprovalExpired" for event in result["events"])
        assert any(event["type"] == "NodeStaled" for event in result["events"])


def test_old_binding_rejected_and_request_changes_can_be_reapproved(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        orch = Orchestrator(store)
        commands = create_and_start(orch)
        commands("open_gate", "run-1", {"node_id": "G1"})
        state = orch.replay("run-1")
        commands(
            "submit_review",
            "run-1",
            {"gate": "G1", "decision": "request_changes", **state.binding},
        )
        assert orch.replay("run-1").nodes["G1"].status == StageStatus.CHANGES_REQUESTED
        commands(
            "submit_review",
            "run-1",
            {"gate": "G1", "decision": "approve", **state.binding},
            actor="ci-bot",
        )
        assert orch.replay("run-1").nodes["G1"].status == StageStatus.SUCCEEDED

    with EventStore(tmp_path / "events-2.sqlite3") as store:
        orch = Orchestrator(store)
        commands = create_and_start(orch)
        approve_gate(commands, orch, "run-1", "G1")
        old = {**orch.replay("run-1").binding}
        commands(
            "change_revision",
            "run-1",
            {**old, "dag_revision": "dag-v2"},
        )
        commands("open_gate", "run-1", {"node_id": "G1"})
        with pytest.raises(ContractError) as caught:
            commands(
                "submit_review",
                "run-1",
                {"gate": "G1", "decision": "approve", **old},
            )
        assert caught.value.code == "APPROVAL_BINDING_MISMATCH"


def test_cooperative_cancel_stops_new_work_but_preserves_running_reconciliation(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        orch = Orchestrator(store)
        commands, intent_id = advance_to_running_stage(orch, "run-1", "S2")
        commands("cancel_run", "run-1", {"reason": "user requested"})
        state = orch.replay("run-1")
        assert state.cancel_requested is True
        assert state.ready_nodes() == []
        with pytest.raises(ContractError) as caught:
            commands("schedule_node", "run-1", {"node_id": "S3"})
        assert caught.value.code == "RUN_CANCELLED"
        commands(
            "record_result",
            "run-1",
            {
                "node_id": "S2",
                "status": "FAILED",
                "intent_event_id": intent_id,
                "error": "cancelled by operator",
            },
        )
        assert orch.replay("run-1").nodes["S2"].status == StageStatus.FAILED
