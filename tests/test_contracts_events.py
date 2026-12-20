"""RunEvent contract, append-only store, replay, and approval tests."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sqlite3

import pytest

from orchestrator.approvals import (
    is_approval_current,
    split_approvals_by_expiry,
)
from orchestrator.contracts import (
    ContractError,
    compute_payload_hash,
    create_event,
    validate_event,
)
from orchestrator.event_store import EventStore

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "orchestrator/golden/event.golden.json"


def load_event() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def make_event(seq: int, event_id: str | None = None, payload: dict | None = None) -> dict:
    return create_event(
        event_id=event_id or f"evt-{seq}",
        run_id="run-1",
        run_seq=seq,
        node_id="S2",
        ts=f"2026-12-20T00:00:{seq:02d}Z",
        actor="system",
        event_type="NodeProgress",
        payload=payload if payload is not None else {"seq": seq},
        trace_id="trace-1",
    )


def test_golden_event_round_trips():
    golden = load_event()
    validate_event(golden)
    rebuilt = create_event(
        event_id=golden["event_id"],
        run_id=golden["run_id"],
        run_seq=golden["run_seq"],
        node_id=golden["node_id"],
        ts=golden["ts"],
        actor=golden["actor"],
        event_type=golden["type"],
        payload=golden["payload"],
        trace_id=golden["trace_id"],
    )
    assert rebuilt == golden
    assert golden["payload_hash"] == compute_payload_hash(golden["payload"])


def test_tampered_payload_hash_is_rejected():
    event = load_event()
    event["payload"]["manifest_digest"] = "0" * 64
    with pytest.raises(ContractError) as caught:
        validate_event(event)
    assert caught.value.code == "PAYLOAD_HASH_MISMATCH"


def test_invalid_sequence_and_unknown_event_type_are_rejected():
    event = make_event(1)
    event["run_seq"] = 0
    with pytest.raises(ContractError):
        validate_event(event)
    invalid_type = make_event(1)
    invalid_type["type"] = "NotInCatalog"
    with pytest.raises(ContractError):
        validate_event(invalid_type)


def test_append_read_last_seq_replay_and_immutability(tmp_path):
    db_path = tmp_path / "events.sqlite3"
    first, second = make_event(1), make_event(2)
    with EventStore(db_path) as store:
        store.append_event(first)
        store.append_event(second)
        assert store.latest_seq("run-1") == 2
        assert [item["run_seq"] for item in store.list_events("run-1")] == [1, 2]
        replay = store.list_events("run-1", last_seq=1)
        assert [item["run_seq"] for item in replay] == [2]
        assert replay[0]['payload'] == {"seq": 2}
        assert store.list_events("run-1") + store.list_events("run-1", 1) != []
        assert store.list_events("run-1", 2) == []
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            store._conn.execute("UPDATE events SET actor = 'tamper'")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            store._conn.execute("DELETE FROM events")


def test_sequence_gap_duplicate_seq_and_duplicate_id_are_rejected(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        store.append_event(make_event(1))
        with pytest.raises(ContractError) as caught:
            store.append_event(make_event(3))
        assert caught.value.code == "EVENT_SEQUENCE_MISMATCH"
        with pytest.raises(ContractError) as caught:
            store.append_event(make_event(1, event_id="new-id"))
        assert caught.value.code == "EVENT_SEQUENCE_MISMATCH"
        store.append_event(make_event(2))
        with pytest.raises(ContractError) as caught:
            store.append_event(make_event(3, event_id="evt-1"))
        assert caught.value.code == "EVENT_ALREADY_EXISTS"
        assert [item["run_seq"] for item in store.list_events("run-1")] == [1, 2]


def test_idempotency_key_executes_once_and_conflicts_on_reuse(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        first = make_event(1, event_id="evt-original")
        stored, created = store.append_event_idempotent("cmd-1", first)
        assert stored == first and created is True
        retry = deepcopy(first)
        retry["event_id"] = "evt-retry"
        retry["run_seq"] = 2
        retry["ts"] = "2026-12-20T00:01:00Z"
        stored_again, created_again = store.append_event_idempotent("cmd-1", retry)
        assert stored_again == first and created_again is False
        assert len(store.list_events("run-1")) == 1
        different = make_event(2, payload={"seq": 999})
        with pytest.raises(ContractError) as caught:
            store.append_event_idempotent("cmd-1", different)
        assert caught.value.code == "IDEMPOTENCY_CONFLICT"


def test_approval_binding_expires_on_any_revision_drift():
    approval = {
        "approval_id": "approval-1",
        "revision_digest": "rev-1",
        "dag_revision": "dag-v1",
        "policy_revision": "policy-v1",
    }
    binding = {
        "revision_digest": "rev-1",
        "dag_revision": "dag-v1",
        "policy_revision": "policy-v1",
    }
    assert is_approval_current(approval, **binding)
    for key in binding:
        drifted = dict(binding)
        drifted[key] += "-changed"
        assert not is_approval_current(approval, **drifted)

    current, expired = split_approvals_by_expiry(
        [
            approval,
            {
                **approval,
                "approval_id": "approval-2",
                "dag_revision": "dag-v2",
            },
        ],
        **binding,
    )
    assert [item["approval_id"] for item in current] == ["approval-1"]
    assert [item["approval_id"] for item in expired] == ["approval-2"]

    with pytest.raises(ContractError) as caught:
        is_approval_current({"approval_id": "broken"}, **binding)
    assert caught.value.code == "INVALID_APPROVAL_BINDING"
