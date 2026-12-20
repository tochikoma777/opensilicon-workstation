"""Read-only projections over the append-only RunEvent fact source."""

from __future__ import annotations

import json
from typing import Any, Mapping

from orchestrator.contracts import ContractError
from orchestrator.dag import default_dag
from orchestrator.engine import Orchestrator
from orchestrator.event_store import EventStore
from orchestrator.reviews import extract_agent_directives, pair_agent_responses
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
    mapping = state.input_mapping
    for node_id in dag.topological_order:
        spec = dag.node(node_id)
        node = state.nodes[node_id]
        display_kind, parent_id = _display_kind(node_id, spec.kind)
        node_mode = None
        if mapping is not None:
            if node_id == "S0":
                node_mode = mapping.get("s0_mode")
            elif node_id == "S1":
                node_mode = mapping.get("s1_mode")
        nodes.append(
            {
                "id": node_id,
                "title": spec.title,
                "kind": spec.kind,
                "display_kind": display_kind,
                "parent_id": parent_id,
                "group": _stage_group(node_id),
                "status": node.status.value,
                "mode": node_mode,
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
        "input_mapping": mapping,
        "s0_mode": mapping.get("s0_mode") if mapping else None,
        "s1_mode": mapping.get("s1_mode") if mapping else None,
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


def input_mapping_projection(store: EventStore, run_id: str) -> dict[str, Any]:
    events = _events_or_404(store, run_id)
    state = Orchestrator(store).replay(run_id)
    mapping = state.input_mapping
    run_requested = next(
        (event for event in events if event["type"] == "RunRequested"), None
    )
    configured = bool(
        run_requested is not None
        and isinstance(run_requested["payload"].get("input_mapping"), Mapping)
    )
    nodes = {
        node_id: {
            "status": state.nodes[node_id].status.value,
            "attempt": state.nodes[node_id].attempt,
            "stale_reason": state.nodes[node_id].stale_reason,
        }
        for node_id in ("S0", "S1")
    }
    return {
        "run_id": run_id,
        "configured": configured,
        "input_mapping": mapping,
        "s0_mode": mapping.get("s0_mode") if mapping else None,
        "s1_mode": mapping.get("s1_mode") if mapping else None,
        "start_node": mapping.get("start_node") if mapping else None,
        "user_source_readonly": (
            mapping.get("user_source_readonly") if mapping else False
        ),
        "skipped_nodes": (mapping.get("skipped_nodes") if mapping else []),
        "nodes": nodes,
        "latest_seq": state.last_seq,
    }


def review_projection(store: EventStore, run_id: str) -> dict[str, Any]:
    events = _events_or_404(store, run_id)
    state = Orchestrator(store).replay(run_id)
    annotations: list[dict[str, Any]] = []
    responses: list[dict[str, Any]] = []
    reviews: list[dict[str, Any]] = []
    expired: list[dict[str, Any]] = []
    binding_fields = ("revision_digest", "dag_revision", "policy_revision")
    for event in events:
        event_type = event["type"]
        payload = event["payload"]
        if event_type in ("ApprovalGranted", "ChangesRequested"):
            reviews.append(
                {
                    "kind": "decision",
                    "event_type": event_type,
                    "gate": payload.get("gate"),
                    "decision": payload.get("decision"),
                    "comment": payload.get("comment", ""),
                    "actor": payload.get("actor", event["actor"]),
                    "binding": {key: payload.get(key) for key in binding_fields},
                    "run_seq": event["run_seq"],
                    "ts": event["ts"],
                    "event_id": event["event_id"],
                }
            )
        elif event_type == "ReviewCommented":
            if isinstance(payload.get("annotation"), Mapping):
                annotation = dict(payload["annotation"])
                annotation.update(
                    {
                        "gate": payload.get("gate"),
                        "event_type": event_type,
                        "actor": event["actor"],
                        "run_seq": event["run_seq"],
                        "ts": event["ts"],
                        "event_id": event["event_id"],
                    }
                )
                annotations.append(annotation)
            elif isinstance(payload.get("agent_response"), Mapping):
                response = dict(payload["agent_response"])
                response.update(
                    {
                        "gate": payload.get("gate"),
                        "event_type": event_type,
                        "actor": event["actor"],
                        "run_seq": event["run_seq"],
                        "ts": event["ts"],
                        "event_id": event["event_id"],
                    }
                )
                responses.append(response)
            else:
                reviews.append(
                    {
                        "kind": "comment",
                        "event_type": event_type,
                        "gate": payload.get("gate"),
                        "decision": payload.get("decision", "comment"),
                        "comment": payload.get("comment", ""),
                        "actor": payload.get("actor", event["actor"]),
                        "binding": {key: payload.get(key) for key in binding_fields},
                        "run_seq": event["run_seq"],
                        "ts": event["ts"],
                        "event_id": event["event_id"],
                    }
                )
        elif event_type == "ApprovalExpired":
            expired.append(
                {
                    "event_type": event_type,
                    "gate": payload.get("gate"),
                    "reason": payload.get("reason", ""),
                    "old_binding": payload.get("old_binding"),
                    "run_seq": event["run_seq"],
                    "ts": event["ts"],
                    "event_id": event["event_id"],
                }
            )
    directives = extract_agent_directives(annotations)
    pairing = pair_agent_responses(directives, responses)
    gates = {
        node_id: {
            "status": state.nodes[node_id].status.value,
            "approval": state.nodes[node_id].approval,
            "approval_expired": state.nodes[node_id].approval_expired,
            "stale_reason": state.nodes[node_id].stale_reason,
        }
        for node_id in state.dag.topological_order
        if state.dag.node(node_id).kind == "gate"
    }
    return {
        "run_id": run_id,
        "binding": state.binding,
        "latest_seq": state.last_seq,
        "reviews": reviews,
        "annotations": annotations,
        "agent_responses": responses,
        "agent_directives": directives,
        "pairs": pairing["pairs"],
        "unanswered_directives": pairing["unanswered"],
        "orphan_responses": pairing["orphan_responses"],
        "approval_expired": expired,
        "gates": gates,
    }


def agent_projection(store: EventStore, run_id: str) -> dict[str, Any]:
    events = _events_or_404(store, run_id)
    contexts: list[dict[str, Any]] = []
    context_trims: list[dict[str, Any]] = []
    invocations: list[dict[str, Any]] = []
    tool_calls: list[dict[str, Any]] = []
    schema_validations: list[dict[str, Any]] = []
    for event in events:
        event_type = event["type"]
        payload = event["payload"]
        base = {
            "run_seq": event["run_seq"],
            "ts": event["ts"],
            "actor": event["actor"],
            "event_id": event["event_id"],
        }
        if event_type == "AgentContextBuilt":
            contexts.append({**base, **dict(payload)})
        elif event_type == "ContextTrimmed":
            context_trims.append({**base, **dict(payload)})
        elif event_type == "ModelInvoked":
            invocation = {**base, **dict(payload)}
            invocations.append(invocation)
        elif event_type == "ToolCalled":
            tool_calls.append({**base, **dict(payload)})
        elif event_type == "SchemaValidated":
            schema_validations.append({**base, **dict(payload)})
    prompt_tokens = sum(
        item["prompt_tokens"]
        for item in invocations
        if isinstance(item.get("prompt_tokens"), int)
    )
    completion_tokens = sum(
        item["completion_tokens"]
        for item in invocations
        if isinstance(item.get("completion_tokens"), int)
    )
    cost_est = sum(
        float(item["cost_est"])
        for item in invocations
        if isinstance(item.get("cost_est"), (int, float))
    )
    failures = [
        {
            "invocation_id": item.get("invocation_id"),
            "stage": item.get("stage"),
            "agent": item.get("agent"),
            "status": item.get("status"),
            "degraded": item.get("degraded"),
            "reason": item.get("failure_reason"),
            "run_seq": item.get("run_seq"),
        }
        for item in invocations
        if item.get("status") != "succeeded" or item.get("degraded")
    ]
    return {
        "run_id": run_id,
        "latest_seq": events[-1]["run_seq"],
        "contexts": contexts,
        "context_trims": context_trims,
        "invocations": invocations,
        "tool_calls": tool_calls,
        "schema_validations": schema_validations,
        "summary": {
            "invocation_count": len(invocations),
            "succeeded_count": sum(
                1 for item in invocations if item.get("status") == "succeeded"
            ),
            "degraded_count": sum(
                1 for item in invocations if item.get("degraded")
            ),
            "total_prompt_tokens": prompt_tokens,
            "total_completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "total_cost_est": cost_est,
            "cost_note": "本地 provider cost_est=0.0 仍记录真实 tokens；未测量 tokens 的调用为 null 且不计入累计",
            "failures": failures,
        },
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
