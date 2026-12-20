"""RunEvent construction and payload-integrity validation."""

from __future__ import annotations

from copy import deepcopy
import secrets
from typing import Any, Mapping

from .common import (
    ContractError,
    ensure_utc_timestamp,
    sha256_json,
    validate_schema,
)

EVENT_SCHEMA_VERSION = "1.0"


def compute_payload_hash(payload: Mapping[str, Any]) -> str:
    return sha256_json(payload)


def create_event(
    *,
    event_id: str,
    run_id: str,
    run_seq: int,
    node_id: str | None,
    ts: str,
    actor: str,
    event_type: str,
    payload: Mapping[str, Any],
    trace_id: str,
    schema_version: str = EVENT_SCHEMA_VERSION,
) -> dict[str, Any]:
    frozen_payload = deepcopy(dict(payload))
    event = {
        "event_id": event_id,
        "run_id": run_id,
        "run_seq": run_seq,
        "node_id": node_id,
        "ts": ts,
        "actor": actor,
        "type": event_type,
        "schema_version": schema_version,
        "payload": frozen_payload,
        "payload_hash": compute_payload_hash(frozen_payload),
        "trace_id": trace_id,
    }
    validate_event(event)
    return event


def validate_event(event: Mapping[str, Any]) -> None:
    validate_schema(event, "run_event")
    ensure_utc_timestamp(event["ts"], "ts")
    expected = compute_payload_hash(event["payload"])
    if not secrets.compare_digest(event["payload_hash"], expected):
        raise ContractError(
            "PAYLOAD_HASH_MISMATCH",
            "payload_hash does not match the canonical event payload",
            {
                "field": "payload_hash",
                "expected": expected,
                "fix": "Recompute payload_hash from canonical JSON payload",
            },
        )
