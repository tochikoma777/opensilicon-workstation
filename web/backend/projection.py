"""Read-only projections over the append-only RunEvent fact source."""

from __future__ import annotations

import json
from typing import Any, Mapping

from orchestrator.contracts import ContractError
from orchestrator.contracts.common import sha256_json
from orchestrator.dag import default_dag
from orchestrator.diagnostics import KNOWN_DIRECTIONS, diagnose_failure
from orchestrator.engine import Orchestrator
from orchestrator.event_store import EventStore
from orchestrator.noise import evaluate_criterion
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
        "enabled": True,
    },
    {
        "id": "signoff_to_floorplan",
        "label": "S10/S11 → S6",
        "from": "S10",
        "to": "S6",
        "enabled": True,
    },
    {
        "id": "verify_to_rtl",
        "label": "S2/S3 → S1",
        "from": "S2",
        "to": "S1",
        "enabled": True,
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
        "back_edge_note": (
            "M2 controlled back edges enabled: difference must be outside measured T, "
            "allowed class only, budget not exhausted, and human confirmation from round 2 / RTL changes"
        ),
        "fix_loop": {
            "policy": state.fix_loop_policy,
            "iterations": state.fix_loop_iterations,
            "back_edges": state.back_edges,
            "noise_suppressed": state.noise_suppressed,
        },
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


def _run_comparability_meta(store: EventStore, run_id: str, events: list[dict[str, Any]]) -> dict[str, Any]:
    state = Orchestrator(store).replay(run_id)
    requested = next((event for event in events if event["type"] == "RunRequested"), None)
    manifest = requested["payload"].get("manifest", {}) if requested else {}
    snapshot = manifest.get("input_snapshot", {}) if isinstance(manifest, Mapping) else {}
    pdk = snapshot.get("pdk", {}) if isinstance(snapshot, Mapping) else {}
    resolved = snapshot.get("resolved_config", {}) if isinstance(snapshot, Mapping) else {}
    rule_set = resolved.get("rule_set") if isinstance(resolved, Mapping) else None
    design_revision = (
        resolved.get("design_revision") if isinstance(resolved, Mapping) else None
    )
    if not isinstance(design_revision, str) or not design_revision:
        design_revision = sha256_json(
            {"source_digests": snapshot.get("source_digests", [])}
            if isinstance(snapshot, Mapping)
            else {}
        )
    return {
        "run_id": run_id,
        "manifest_digest": state.manifest_digest,
        "design_revision": design_revision,
        "dag_revision": state.binding.get("dag_revision"),
        "policy_revision": state.binding.get("policy_revision"),
        "pdk": {
            "id": pdk.get("id") if isinstance(pdk, Mapping) else None,
            "digest": pdk.get("digest") if isinstance(pdk, Mapping) else None,
        },
        "rule_set": rule_set if isinstance(rule_set, str) and rule_set else "default",
        "run_digest": state.manifest_digest,
    }


def _parse_metric_entry(name: str, raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, Mapping):
        if "value" not in raw:
            return None
        entry = dict(raw)
        entry["metric"] = raw.get("metric", name)
        return entry
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return {"metric": name, "value": float(raw)}
    return None


def _collect_metrics(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for event in events:
        payload = event["payload"]
        if event["type"] == "MetricRecorded":
            name = payload.get("metric")
            if isinstance(name, str) and name:
                entry = dict(payload)
                entry["value"] = payload.get("value")
                entry.setdefault("node_id", event.get("node_id"))
                entry["run_seq"] = event["run_seq"]
                latest[name] = entry
        elif event["type"] == "StageExecutionResult":
            result = payload.get("result")
            if not isinstance(result, Mapping):
                continue
            metrics = result.get("metrics")
            entries: list[dict[str, Any]] = []
            if isinstance(metrics, Mapping):
                for name, raw in metrics.items():
                    parsed = _parse_metric_entry(str(name), raw)
                    if parsed:
                        entries.append(parsed)
            elif isinstance(metrics, list):
                for raw in metrics:
                    if isinstance(raw, Mapping):
                        parsed = dict(raw)
                        name = parsed.get("metric")
                        if isinstance(name, str) and name:
                            entries.append(parsed)
            for entry in entries:
                name = entry["metric"]
                entry.setdefault("node_id", event.get("node_id"))
                entry.setdefault("attempt", payload.get("attempt"))
                entry["run_seq"] = event["run_seq"]
                latest[name] = entry
    return latest


def _attempt_rows(
    events: list[dict[str, Any]], node_id: str | None
) -> tuple[str | None, list[dict[str, Any]]]:
    attempts_by_node: dict[str, dict[int, dict[str, Any]]] = {}
    current_attempt: int | None = None
    for event in events:
        payload = event["payload"]
        node = event.get("node_id")
        if event["type"] == "NodeStarted":
            current_attempt = int(payload.get("attempt", 1))
        elif event["type"] == "StageExecutionResult" and node:
            attempt = int(payload.get("attempt") or current_attempt or 1)
            row = attempts_by_node.setdefault(node, {}).setdefault(
                attempt,
                {
                    "node_id": node,
                    "attempt": attempt,
                    "status": payload.get("status"),
                    "metrics": {},
                    "run_seq_start": event["run_seq"],
                },
            )
            row["status"] = payload.get("status")
            row["run_seq_end"] = event["run_seq"]
            result = payload.get("result")
            if isinstance(result, Mapping):
                metrics = result.get("metrics")
                if isinstance(metrics, Mapping):
                    for name, raw in metrics.items():
                        parsed = _parse_metric_entry(str(name), raw)
                        if parsed is not None:
                            row["metrics"][str(name)] = parsed
                elif isinstance(metrics, list):
                    for raw in metrics:
                        if isinstance(raw, Mapping) and isinstance(raw.get("metric"), str):
                            row["metrics"][raw["metric"]] = dict(raw)
    if node_id is None:
        candidates = [
            (node, len(rows))
            for node, rows in attempts_by_node.items()
            if len(rows) >= 2
        ]
        if candidates:
            node_id = sorted(candidates, key=lambda item: (-item[1], item[0]))[0][0]
        elif attempts_by_node:
            node_id = sorted(attempts_by_node, key=lambda item: item)[-1]
    if node_id is None or node_id not in attempts_by_node:
        return node_id, []
    rows = [
        {
            "node_id": node_id,
            "attempt": attempt,
            "status": row["status"],
            "metrics": row["metrics"],
            "run_seq_start": row.get("run_seq_start"),
            "run_seq_end": row.get("run_seq_end"),
        }
        for attempt, row in sorted(attempts_by_node[node_id].items())
    ]
    return node_id, rows


def _metric_values(entry: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(entry, Mapping):
        return None
    return {
        "value": entry.get("value"),
        "unit": entry.get("unit"),
        "threshold": entry.get("threshold"),
        "direction": entry.get("direction"),
    }


def _compare_markdown(data: Mapping[str, Any]) -> str:
    lines = [
        f"# Compare report: {data['run_id']}"
        + (f" vs {data['other_run_id']}" if data.get("other_run_id") else ""),
        "",
        f"- mode: {data['mode']}",
        f"- comparable: {str(data['comparable']).lower()}",
        f"- T_calibrated: {str(data['T_calibrated']).lower()}",
        f"- better/worse claim allowed: {str(data['better_worse_allowed']).lower()}",
        "",
    ]
    if not data["comparable"]:
        lines.append("> 可比键不一致：不可比（design revision / PDK / 规则集不同）。")
        lines.append("")
    if not data["T_calibrated"]:
        lines.append("> T 未标定：禁止展示「优于/劣于」，比较项一律 unevaluated。")
        lines.append("")
    lines.extend(
        [
            "| metric | baseline | current | delta | noise T | class | verdict | claim |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    for item in data["metrics"]:
        noise_t = item.get("noise_T")
        noise_text = (
            f"[{noise_t['T_low']}, {noise_t['T_high']}]"
            if isinstance(noise_t, Mapping)
            else "uncalibrated"
        )
        lines.append(
            "| {metric} | {baseline} | {current} | {delta} | {noise} | {klass} | {verdict} | {claim} |".format(
                metric=item.get("metric"),
                baseline=item.get("baseline"),
                current=item.get("current"),
                delta=item.get("delta"),
                noise=noise_text,
                klass=item.get("class"),
                verdict=item.get("display_verdict"),
                claim=str(item.get("comparison_allowed")).lower(),
            )
        )
    lines.append("")
    lines.append(
        "声明边界：任何改善/退化声明仅在 T 已标定且差异在 T 外时为 true；"
        "几何/坐标以 µm 存储，不使用屏幕像素。"
    )
    return "\n".join(lines) + "\n"


def compare_projection(
    store: EventStore,
    run_id: str,
    *,
    other_run_id: str | None = None,
    node_id: str | None = None,
    attempt_a: int | None = None,
    attempt_b: int | None = None,
) -> dict[str, Any]:
    events = _events_or_404(store, run_id)
    baseline_meta = _run_comparability_meta(store, run_id, events)
    baseline_state = Orchestrator(store).replay(run_id)
    profile = baseline_state.latest_noise_profile()
    attempts: list[dict[str, Any]] = []
    selected_node = node_id
    if other_run_id is not None:
        if other_run_id == run_id:
            raise ContractError(
                "INVALID_COMPARE",
                "other_run must differ from run_id",
                {"field": "other_run", "fix": "Choose two different Runs"},
            )
        other_events = _events_or_404(store, other_run_id)
        current_meta = _run_comparability_meta(store, other_run_id, other_events)
        other_state = Orchestrator(store).replay(other_run_id)
        if profile is None:
            profile = other_state.latest_noise_profile()
        baseline_metrics = _collect_metrics(events)
        current_metrics = _collect_metrics(other_events)
        mode = "cross_run"
    else:
        current_meta = dict(baseline_meta)
        selected_node, attempts = _attempt_rows(events, node_id)
        if attempts:
            baseline_row = attempts[0]
            current_row = attempts[-1]
            if attempt_a is not None:
                matches = [row for row in attempts if row["attempt"] == attempt_a]
                if not matches:
                    raise ContractError(
                        "INVALID_COMPARE",
                        f"attempt_a {attempt_a} not found for {selected_node}",
                        {"field": "attempt_a", "fix": "Choose an existing attempt"},
                    )
                baseline_row = matches[0]
            if attempt_b is not None:
                matches = [row for row in attempts if row["attempt"] == attempt_b]
                if not matches:
                    raise ContractError(
                        "INVALID_COMPARE",
                        f"attempt_b {attempt_b} not found for {selected_node}",
                        {"field": "attempt_b", "fix": "Choose an existing attempt"},
                    )
                current_row = matches[0]
            baseline_metrics = baseline_row["metrics"]
            current_metrics = current_row["metrics"]
        else:
            baseline_metrics = _collect_metrics(events)
            current_metrics = baseline_metrics
        mode = "cross_attempt" if attempts else "none"
    comparable = (
        baseline_meta["design_revision"] == current_meta["design_revision"]
        and baseline_meta["pdk"] == current_meta["pdk"]
        and baseline_meta["rule_set"] == current_meta["rule_set"]
    )
    metric_names = sorted(set(baseline_metrics) | set(current_metrics))
    rows: list[dict[str, Any]] = []
    for name in metric_names:
        baseline_entry = baseline_metrics.get(name)
        current_entry = current_metrics.get(name)
        baseline_value = baseline_entry.get("value") if isinstance(baseline_entry, Mapping) else None
        current_value = current_entry.get("value") if isinstance(current_entry, Mapping) else None
        meta = current_entry if isinstance(current_entry, Mapping) else baseline_entry
        meta = meta if isinstance(meta, Mapping) else {}
        threshold = meta.get("threshold")
        direction = meta.get("direction") or KNOWN_DIRECTIONS.get(name, "higher_is_better")
        evaluated = evaluate_criterion(
            metric=name,
            baseline=baseline_value,
            current=current_value,
            threshold=threshold,
            direction=direction,
            profile=profile,
        )
        evaluated["unit"] = meta.get("unit")
        evaluated["baseline_ref"] = baseline_entry
        evaluated["current_ref"] = current_entry
        if not comparable:
            evaluated["comparison_allowed"] = False
            evaluated["display_verdict"] = "unevaluated"
            evaluated["class"] = "unevaluated"
            evaluated["result"] = "unevaluated"
            evaluated["reason"] = "可比键不一致（不可比），禁止展示优于/劣于"
        rows.append(evaluated)
    calibrated = bool(profile and profile.get("calibrated"))
    data: dict[str, Any] = {
        "run_id": run_id,
        "other_run_id": other_run_id,
        "mode": mode,
        "stage": selected_node,
        "comparable": comparable,
        "comparability": {
            "baseline": baseline_meta,
            "current": current_meta,
            "keys": ["design_revision", "pdk", "rule_set", "run_digest"],
            "note": "可比键 = 同一设计修订 + 同一 PDK/版本 + 同一规则集 + 两个 Run digest",
        },
        "noise_profile": profile,
        "T_calibrated": calibrated,
        "better_worse_allowed": comparable and calibrated,
        "forbidden_verdicts": [] if comparable and calibrated else ["优于", "劣于"],
        "metrics": rows,
        "attempts": attempts,
        "latest_seq": baseline_state.last_seq,
    }
    data["markdown"] = _compare_markdown(data)
    return data


def diagnostics_projection(
    store: EventStore,
    run_id: str,
    *,
    node_id: str | None = None,
) -> dict[str, Any]:
    events = _events_or_404(store, run_id)
    state = Orchestrator(store).replay(run_id)
    recorded: list[dict[str, Any]] = []
    for event in events:
        if event["type"] != "DiagnosisCompleted":
            continue
        payload = event["payload"]
        diagnosis = dict(payload.get("diagnosis", {}))
        diagnosis.update(
            {
                "stage": payload.get("stage", diagnosis.get("stage")),
                "recorded": True,
                "run_seq": event["run_seq"],
                "ts": event["ts"],
                "event_id": event["event_id"],
            }
        )
        recorded.append(diagnosis)
    if node_id is not None:
        state.node_state(node_id)
        recorded = [item for item in recorded if item.get("stage") == node_id]
    stages_with_diagnosis = {item.get("stage") for item in recorded}
    auto: list[dict[str, Any]] = []
    log_entries = logs_projection(store, run_id)["entries"]
    for stage_id in state.dag.topological_order:
        if node_id is not None and stage_id != node_id:
            continue
        node = state.nodes[stage_id]
        if node.status not in (
            StageStatus.FAILED,
            StageStatus.BLOCKED,
            StageStatus.INCONCLUSIVE,
        ):
            continue
        if stage_id in stages_with_diagnosis:
            continue
        diagnosis = diagnose_failure(
            stage=stage_id,
            error=node.last_error or f"{stage_id} is {node.status.value}",
            logs=log_entries,
            metrics=None,
            noise_profile=state.latest_noise_profile(),
        )
        diagnosis.update(
            {
                "recorded": False,
                "run_seq": None,
                "ts": None,
                "event_id": None,
                "stage_status": node.status.value,
            }
        )
        auto.append(diagnosis)
    diagnoses = recorded + ([] if node_id is not None and recorded else auto)
    error_anchors = [
        {
            "event_type": "NodeFailed",
            "node_id": stage_id,
            "run_seq": state.nodes[stage_id].results.get(state.nodes[stage_id].attempt),
        }
        for stage_id in state.dag.topological_order
        if state.nodes[stage_id].status == StageStatus.FAILED
    ]
    return {
        "run_id": run_id,
        "latest_seq": state.last_seq,
        "diagnoses": diagnoses,
        "failed_stages": [
            stage_id
            for stage_id in state.dag.topological_order
            if state.nodes[stage_id].status
            in (StageStatus.FAILED, StageStatus.BLOCKED, StageStatus.INCONCLUSIVE)
        ],
        "error_anchors": error_anchors,
        "noise_profile": state.latest_noise_profile(),
        "suggested_actions_require_confirmation": True,
        "hard_acceptance": False,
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
