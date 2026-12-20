"""Read-only projections over the append-only RunEvent fact source."""

from __future__ import annotations

import json
from typing import Any, Mapping

from orchestrator.contracts import ContractError
from orchestrator.dag import default_dag
from orchestrator.engine import Orchestrator
from orchestrator.event_store import EventStore
from orchestrator.states import StageStatus


class RunNotFoundError(LookupError):
    def __init__(self, run_id: str):
        super().__init__(f"Run not found: {run_id}")
        self.run_id = run_id


BACK_EDGES = (
    {
        "id": "route_to_synth",
        "label": "S9 → S5",
        "from": "S9",
        "to": "S5",
        "enabled": False,
    },
    {
        "id": "signoff_to_floorplan",
        "label": "S10/S11 → S6",
        "from": "S10",
        "to": "S6",
        "enabled": False,
    },
    {
        "id": "verify_to_rtl",
        "label": "S2/S3 → S1",
        "from": "S2",
        "to": "S1",
        "enabled": False,
    },
)


def _events_or_404(store: EventStore, run_id: str) -> list[dict[str, Any]]:
    events = store.list_events(run_id, 0)
    if not events:
        raise RunNotFoundError(run_id)
    return events


def _stage_group(node_id: str) -> str:
    if node_id.startswith("S"):
        digits = "".join(char for char in node_id[1:] if char.isdigit())
        if digits:
            number = int(digits)
            if number <= 4:
                return "spec_design"
            if number <= 9:
                return "synth_physical"
            return "signoff"
    return "gate"


def _display_kind(node_id: str, kind: str) -> tuple[str, str | None]:
    if kind == "gate":
        return "gate", None
    if node_id == "S2'":
        return "checkpoint", "S2"
    if node_id == "S5b":
        return "checkpoint", "S5"
    if node_id == "S15":
        return "evidence", None
    return "stage", None


def flow_projection(store: EventStore, run_id: str) -> dict[str, Any]:
    events = _events_or_404(store, run_id)
    dag = default_dag()
    state = Orchestrator(store, dag=dag).replay(run_id)
    progress: dict[str, dict[str, Any]] = {}
    for event in events:
        if event["type"] == "NodeProgress" and event["node_id"] is not None:
            payload = event["payload"]
            progress[event["node_id"]] = {
                "anchor": payload.get("anchor", payload.get("progress_anchor")),
                "percent": payload.get("percent"),
                "message": payload.get("message", ""),
                "run_seq": event["run_seq"],
            }
    nodes = []
    for node_id in dag.topological_order:
        spec = dag.node(node_id)
        node = state.nodes[node_id]
        display_kind, parent_id = _display_kind(node_id, spec.kind)
        nodes.append(
            {
                "id": node_id,
                "title": spec.title,
                "kind": spec.kind,
                "display_kind": display_kind,
                "parent_id": parent_id,
                "group": _stage_group(node_id),
                "status": node.status.value,
                "attempt": node.attempt,
                "scheduled": node.scheduled,
                "stale_reason": node.stale_reason,
                "progress_anchor": progress.get(node_id),
                "approval": node.approval,
                "approval_expired": node.approval_expired,
                "dependencies": list(spec.depends_on),
                "skippable": spec.skippable,
            }
        )
    return {
        "run_id": run_id,
        "manifest_digest": state.manifest_digest,
        "binding": state.binding,
        "started": state.started,
        "cancel_requested": state.cancel_requested,
        "cancel_reason": state.cancel_reason,
        "complete_succeeded": state.complete_succeeded,
        "latest_seq": state.last_seq,
        "nodes": nodes,
        "groups": [
            {"id": "spec_design", "label": "规格与设计", "range": "S0–S4"},
            {"id": "synth_physical", "label": "综合与物理", "range": "S5–S9"},
            {"id": "signoff", "label": "Sign-off", "range": "S10–S15"},
        ],
        "back_edges": [dict(edge) for edge in BACK_EDGES],
        "back_edge_note": "Visualization only; controlled back-edge execution is out of M0 scope",
    }


def logs_projection(
    store: EventStore,
    run_id: str,
    *,
    last_seq: int = 0,
    node_id: str | None = None,
    level: str | None = None,
) -> dict[str, Any]:
    if not isinstance(last_seq, int) or isinstance(last_seq, bool) or last_seq < 0:
        raise ContractError(
            "INVALID_LAST_SEQ",
            "last_seq must be a non-negative integer",
            {"field": "last_seq", "fix": "Use an integer >= 0"},
        )
    all_events = _events_or_404(store, run_id)
    attempts: dict[str, int] = {}
    bounds: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    for event in all_events:
        seq = event["run_seq"]
        event_node = event["node_id"]
        kind = event["type"]
        payload = event["payload"]
        entry: dict[str, Any] | None = None
        if kind == "NodeStarted":
            attempt = int(payload.get("attempt", attempts.get(event_node or "", 0) + 1))
            attempts[event_node or ""] = attempt
            reason = payload.get("reason") or ("首次执行" if attempt == 1 else "重跑")
            entry = {
                "kind": "attempt_boundary",
                "message": f"── attempt {attempt} 开始（{event_node}：{reason}）──",
                "level": "info",
                "node_id": event_node,
                "attempt": attempt,
            }
            if seq > last_seq:
                bounds.append(
                    {
                        "run_seq": seq,
                        "node_id": event_node,
                        "attempt": attempt,
                        "reason": reason,
                    }
                )
        elif kind == "NodeProgress":
            entry = {
                "kind": "log",
                "message": payload.get("message")
                or json.dumps(payload, ensure_ascii=False, sort_keys=True),
                "level": payload.get("level", "info"),
                "node_id": event_node,
                "attempt": attempts.get(event_node or ""),
                "anchor": payload.get("anchor", payload.get("progress_anchor")),
                "stream": payload.get("stream", "event"),
            }
        else:
            error_types = {
                "NodeFailed",
                "ApprovalExpired",
                "ChangesRequested",
                "RunCancelled",
            }
            entry = {
                "kind": "event",
                "message": payload.get("message") or kind,
                "event_type": kind,
                "level": "error" if kind in error_types else "info",
                "node_id": event_node,
                "attempt": attempts.get(event_node or ""),
                "payload": payload,
            }
        if entry is None or seq <= last_seq:
            continue
        entry.update(
            {
                "run_seq": seq,
                "ts": event["ts"],
                "actor": event["actor"],
                "event_type": kind,
            }
        )
        entries.append(entry)
    if node_id is not None:
        entries = [
            entry
            for entry in entries
            if entry.get("node_id") == node_id
        ]
    if level is not None:
        entries = [
            entry
            for entry in entries
            if entry["kind"] == "attempt_boundary" or entry["level"] == level
        ]
    latest = all_events[-1]["run_seq"]
    return {
        "run_id": run_id,
        "last_seq": last_seq,
        "latest_seq": latest,
        "has_more": latest > last_seq,
        "entries": entries,
        "attempt_bounds": bounds,
    }


def events_projection(
    store: EventStore, run_id: str, *, last_seq: int = 0
) -> dict[str, Any]:
    all_events = _events_or_404(store, run_id)
    events = store.list_events(run_id, last_seq)
    return {
        "run_id": run_id,
        "last_seq": last_seq,
        "latest_seq": all_events[-1]["run_seq"],
        "events": events,
    }


def artifacts_projection(store: EventStore, run_id: str) -> dict[str, Any]:
    events = _events_or_404(store, run_id)
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add(item: Mapping[str, Any], event: Mapping[str, Any]) -> None:
        uri = item.get("uri")
        digest = item.get("sha256")
        if not isinstance(uri, str) or not isinstance(digest, str):
            return
        key = (uri, digest)
        if key in seen:
            return
        seen.add(key)
        found.append(
            {
                "kind": item.get("kind"),
                "uri": uri,
                "sha256": digest,
                "geometry_digest": item.get("geometry_digest"),
                "size": item.get("size"),
                "producer": item.get("producer"),
                "inputs": item.get("inputs", []),
                "node_id": event["node_id"],
                "run_seq": event["run_seq"],
                "attempt": None,
            }
        )

    for event in events:
        kind = event["type"]
        payload = event["payload"]
        if kind == "ArtifactPublished":
            artifact = payload.get("artifact", payload)
            if isinstance(artifact, Mapping):
                add(artifact, event)
        elif kind == "StageExecutionResult":
            result = payload.get("result")
            if isinstance(result, Mapping):
                for artifact in result.get("artifacts", []):
                    if isinstance(artifact, Mapping):
                        add(artifact, event)
        elif kind == "EvidenceBundleExported":
            nested = payload.get("evidence", payload)
            if isinstance(nested, Mapping):
                for artifact in nested.get("artifacts", []):
                    if isinstance(artifact, Mapping):
                        add(artifact, event)
    return {"run_id": run_id, "artifacts": found, "latest_seq": events[-1]["run_seq"]}
