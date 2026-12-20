"""SQLite-backed append-only RunEvent store."""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Any, Callable, Iterator, Mapping, Sequence

from orchestrator.contracts.common import ContractError, canonical_json_bytes, sha256_json
from orchestrator.contracts.event import validate_event

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    run_seq INTEGER NOT NULL CHECK (run_seq > 0),
    node_id TEXT,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    type TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    payload TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    trace_id TEXT NOT NULL,
    UNIQUE (run_id, run_seq)
);
CREATE INDEX IF NOT EXISTS events_run_seq_idx ON events (run_id, run_seq);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    idempotency_key TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    command_fingerprint TEXT NOT NULL,
    result_event_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS command_results (
    idempotency_key TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    command_fingerprint TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS events_no_update
BEFORE UPDATE ON events
BEGIN
    SELECT RAISE(ABORT, 'append-only: UPDATE is forbidden');
END;
CREATE TRIGGER IF NOT EXISTS events_no_delete
BEFORE DELETE ON events
BEGIN
    SELECT RAISE(ABORT, 'append-only: DELETE is forbidden');
END;
"""


class EventStore:
    def __init__(self, db_path: Path | str):
        self.db_path = str(db_path)
        self._conn = sqlite3.connect(self.db_path, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> EventStore:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")

    def append_event(self, event: Mapping[str, Any]) -> dict[str, Any]:
        validate_event(event)
        with self._transaction():
            self._insert_event(event)
        return dict(event)

    def append_event_idempotent(
        self, idempotency_key: str, event: Mapping[str, Any]
    ) -> tuple[dict[str, Any], bool]:
        if not isinstance(idempotency_key, str) or not idempotency_key:
            raise ContractError(
                "INVALID_IDEMPOTENCY_KEY",
                "Idempotency key must be a non-empty string",
                {"field": "idempotency_key", "fix": "Provide a non-empty key"},
            )
        validate_event(event)
        fingerprint = sha256_json(
            {
                "run_id": event["run_id"],
                "node_id": event["node_id"],
                "type": event["type"],
                "payload": event["payload"],
            }
        )
        with self._transaction():
            existing = self._conn.execute(
                "SELECT * FROM idempotency_keys WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None:
                if (
                    existing["run_id"] != event["run_id"]
                    or existing["command_fingerprint"] != fingerprint
                ):
                    raise ContractError(
                        "IDEMPOTENCY_CONFLICT",
                        "Idempotency key was reused with a different command",
                        {
                            "field": "idempotency_key",
                            "fix": "Use a new key for a different command",
                        },
                    )
                return self.get_event(existing["result_event_id"]), False
            self._insert_event(event)
            self._conn.execute(
                """
                INSERT INTO idempotency_keys (
                    idempotency_key, run_id, command_fingerprint,
                    result_event_id, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    idempotency_key,
                    event["run_id"],
                    fingerprint,
                    event["event_id"],
                    event["ts"],
                ),
            )
        return dict(event), True

    def append_command_idempotent(
        self,
        idempotency_key: str,
        run_id: str,
        fingerprint: str,
        build_events: Callable[[int], Sequence[Mapping[str, Any]]],
    ) -> tuple[list[dict[str, Any]], bool]:
        if not isinstance(idempotency_key, str) or not idempotency_key:
            raise ContractError(
                "INVALID_IDEMPOTENCY_KEY",
                "Idempotency key must be a non-empty string",
                {"field": "idempotency_key", "fix": "Provide a non-empty key"},
            )
        with self._transaction():
            existing = self._conn.execute(
                "SELECT * FROM command_results WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None:
                if (
                    existing["run_id"] != run_id
                    or existing["command_fingerprint"] != fingerprint
                ):
                    raise ContractError(
                        "IDEMPOTENCY_CONFLICT",
                        "Idempotency key was reused with a different command",
                        {
                            "field": "idempotency_key",
                            "fix": "Use a new key for a different command",
                        },
                    )
                event_ids = json.loads(existing["result_json"])["event_ids"]
                return [self.get_event(event_id) for event_id in event_ids], False

            start_seq = self.latest_seq(run_id) + 1
            events = [dict(event) for event in build_events(start_seq)]
            if not events:
                raise ContractError(
                    "COMMAND_NO_EVENTS",
                    "Command handler produced no events",
                    {"fix": "Append at least one event for every accepted command"},
                )
            for offset, event in enumerate(events):
                expected_seq = start_seq + offset
                if event["run_id"] != run_id or event["run_seq"] != expected_seq:
                    raise ContractError(
                        "EVENT_SEQUENCE_MISMATCH",
                        "Command emitted an event with invalid Run or sequence",
                        {
                            "field": "run_seq",
                            "expected": expected_seq,
                            "fix": "Build events from the provided starting sequence",
                        },
                    )
                validate_event(event)
                self._insert_event(event)
            event_ids = [event["event_id"] for event in events]
            self._conn.execute(
                """
                INSERT INTO command_results (
                    idempotency_key, run_id, command_fingerprint,
                    result_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    idempotency_key,
                    run_id,
                    fingerprint,
                    json.dumps({"event_ids": event_ids}, separators=(",", ":")),
                    events[-1]["ts"],
                ),
            )
        return events, True

    def _insert_event(self, event: Mapping[str, Any]) -> None:
        duplicate = self._conn.execute(
            "SELECT 1 FROM events WHERE event_id = ?", (event["event_id"],)
        ).fetchone()
        if duplicate is not None:
            raise ContractError(
                "EVENT_ALREADY_EXISTS",
                "event_id already exists",
                {"field": "event_id", "fix": "Use a globally unique event_id"},
            )
        row = self._conn.execute(
            "SELECT COALESCE(MAX(run_seq), 0) AS latest FROM events WHERE run_id = ?",
            (event["run_id"],),
        ).fetchone()
        expected_seq = row["latest"] + 1
        if event["run_seq"] != expected_seq:
            raise ContractError(
                "EVENT_SEQUENCE_MISMATCH",
                "run_seq must increase by exactly one per Run",
                {
                    "field": "run_seq",
                    "expected": expected_seq,
                    "fix": "Append the next event sequence without gaps or duplicates",
                },
            )
        payload_text = canonical_json_bytes(event["payload"]).decode("utf-8")
        self._conn.execute(
            """
            INSERT INTO events (
                event_id, run_id, run_seq, node_id, ts, actor, type,
                schema_version, payload, payload_hash, trace_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event["event_id"],
                event["run_id"],
                event["run_seq"],
                event["node_id"],
                event["ts"],
                event["actor"],
                event["type"],
                event["schema_version"],
                payload_text,
                event["payload_hash"],
                event["trace_id"],
            ),
        )

    def get_event(self, event_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM events WHERE event_id = ?", (event_id,)
        ).fetchone()
        return self._row_to_event(row) if row is not None else None

    def latest_seq(self, run_id: str) -> int:
        row = self._conn.execute(
            "SELECT COALESCE(MAX(run_seq), 0) AS latest FROM events WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        return int(row["latest"])

    def list_events(self, run_id: str, last_seq: int = 0) -> list[dict[str, Any]]:
        if not isinstance(last_seq, int) or isinstance(last_seq, bool) or last_seq < 0:
            raise ContractError(
                "INVALID_LAST_SEQ",
                "last_seq must be a non-negative integer",
                {"field": "last_seq", "fix": "Provide an integer >= 0"},
            )
        rows = self._conn.execute(
            """
            SELECT * FROM events
            WHERE run_id = ? AND run_seq > ?
            ORDER BY run_seq ASC
            """,
            (run_id, last_seq),
        ).fetchall()
        return [self._row_to_event(row) for row in rows]

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "event_id": row["event_id"],
            "run_id": row["run_id"],
            "run_seq": row["run_seq"],
            "node_id": row["node_id"],
            "ts": row["ts"],
            "actor": row["actor"],
            "type": row["type"],
            "schema_version": row["schema_version"],
            "payload": json.loads(row["payload"]),
            "payload_hash": row["payload_hash"],
            "trace_id": row["trace_id"],
        }
