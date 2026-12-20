"""Crash-recovery inspection for pending intents without repeating side effects."""

from __future__ import annotations

from typing import Any

from orchestrator.dag import Dag, default_dag
from orchestrator.engine import Orchestrator
from orchestrator.event_store import EventStore


def recovery_plan(
    store: EventStore, run_id: str, *, dag: Dag | None = None
) -> dict[str, Any]:
    state = Orchestrator(store, dag=dag or default_dag()).replay(run_id)
    pending = [
        {
            "node_id": node.node_id,
            "attempt": node.attempt,
            "intent_event_id": node.intent_event_id,
            "intent_attempt": node.intent_attempt,
        }
        for node in state.pending_intents()
    ]
    return {
        "run_id": run_id,
        "last_seq": state.last_seq,
        "requires_reconciliation": bool(pending),
        "pending_intents": pending,
        "ready_nodes": [] if pending else state.ready_nodes(),
        "action": "reconcile_artifacts_then_record_result"
        if pending
        else "resume_scheduler",
    }
