"""Runnable UI APIs for Run creation, gates, and fixture stage execution.

The stage executor in this module is an explicitly labeled UI fixture: it drives
the real append-only EventStore/Orchestrator state machine for UI end-to-end
verification, but it is NOT an LLM or EDA execution and never claims chip
signoff evidence."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import sqlite3
from typing import Any, Mapping
from uuid import uuid4

import yaml

from orchestrator import EventStore, Orchestrator
from orchestrator.contracts import ContractError, create_manifest, sha256_json
from orchestrator.input_mapping import build_input_mapping
from web.backend.projection import flow_projection, review_projection

ROOT = Path(__file__).resolve().parents[2]
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
FORMAL_SKIPS = (
    ("S2'", "未获得 + 原因：形式层默认 SKIPPED（D17 B-3；kepler-formal not_adopted / sby,yosys not_installed）"),
    ("S5b", "未获得 + 原因：形式层默认 SKIPPED（D17 B-3；kepler-formal not_adopted / sby,yosys not_installed）"),
)


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _sha256_text(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _command(
    store: EventStore,
    run_id: str,
    command: str,
    payload: Mapping[str, Any],
    *,
    actor: str,
    idempotency_key: str | None,
) -> dict[str, Any]:
    orchestrator = Orchestrator(store)
    return orchestrator.handle(
        command,
        run_id=run_id,
        payload=payload,
        idempotency_key=idempotency_key or f"ui-{uuid4().hex}",
        actor=actor,
    )


def _tool_digest() -> dict[str, str]:
    adapter = yaml.safe_load((ROOT / "adapters/librelane/adapter.yaml").read_text(encoding="utf-8"))
    return {
        "name": str(adapter.get("name", "librelane")),
        "version_commit": str(adapter.get("version_pin") or "unknown"),
        "image_digest": str(adapter.get("image_digest") or "unknown"),
    }


def _pdk_digest() -> dict[str, str]:
    pdk = yaml.safe_load((ROOT / "pdk_configs/sky130a/pdk.yaml").read_text(encoding="utf-8"))
    return {"id": str(pdk.get("id", "sky130a")), "digest": str(pdk.get("digest", "unknown"))}


def _manifest(
    run_id: str,
    source_digests: list[dict[str, str]],
    *,
    execution_mode: str,
) -> dict[str, Any]:
    from ci.m0_flow import dag_revision, policy_revision

    return create_manifest(
        {
            "run_id": run_id,
            "input_snapshot": {
                "source_digests": source_digests,
                "resolved_config": {
                    "mode": execution_mode,
                    "pdk": "sky130a",
                    "threads": 1,
                    "executor": "ui-fixture",
                },
                "dag_revision": dag_revision(),
                "policy_revision": policy_revision(),
                "pdk": _pdk_digest(),
                "tools": [_tool_digest()],
                "environment": {
                    "threads": 1,
                    "cpu_arch": platform.machine() or "unknown",
                    "build": f"python-{platform.python_version()}",
                    "seed_set": [0],
                    "env_allowlist": [],
                },
                "llm": {
                    "mode": "enabled",
                    "provider": "fixture",
                    "model": "fixture-v1",
                    "temperature": 0.0,
                    "seed": 0,
                },
            },
            "parent_run_id": None,
            "retry_of": None,
            "approvals": [],
            "reproduce_command": (
                f"ui-fixture: POST /api/v1/runs/{run_id}/stages/<node>/execute "
                "(fixture executor; not EDA/LLM signoff)"
            ),
            "created_at": _utc_now(),
        }
    )


def create_ui_run(
    payload: Mapping[str, Any],
    *,
    db_path: Path | str,
    workspace_root: Path | str = "runs/ui",
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    requirement = str(payload.get("requirement") or "")
    spec = str(payload.get("spec") or "")
    rtl = str(payload.get("rtl") or "")
    skip_s0 = bool(payload.get("skip_s0", False))
    skip_s1 = bool(payload.get("skip_s1", False))
    mapping = build_input_mapping(
        has_requirement=bool(requirement.strip()),
        has_spec=bool(spec.strip()),
        has_rtl=bool(rtl.strip()),
        skip_s0=skip_s0,
        skip_s1=skip_s1,
        skip_s0_reason=payload.get("skip_s0_reason"),
        skip_s1_reason=payload.get("skip_s1_reason"),
    )
    raw_run_id = payload.get("run_id")
    run_id = str(raw_run_id).strip() if raw_run_id else f"ui-{uuid4().hex[:10]}"
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ContractError(
            "INVALID_RUN_ID",
            "run_id must be 1-80 chars of letters, digits, '.', '_' or '-'",
            {"field": "run_id", "fix": "Use a safe run_id or omit it for auto-generation"},
        )
    workspace = (Path(workspace_root) / run_id).resolve()
    inputs_dir = workspace / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)
    source_digests: list[dict[str, str]] = []
    for name, text in (
        ("ui/requirement.md", requirement),
        ("ui/spec.md", spec),
        ("ui/rtl.v", rtl),
    ):
        if not text.strip():
            continue
        target = inputs_dir / Path(name).name
        target.write_text(text, encoding="utf-8")
        source_digests.append({"path_or_uri": f"{name}", "sha256": _sha256_text(text)})
    if not source_digests:
        request_text = json.dumps(
            {"skip_s0": skip_s0, "skip_s1": skip_s1, "run_id": run_id},
            ensure_ascii=False,
            sort_keys=True,
        )
        (inputs_dir / "request.json").write_text(request_text, encoding="utf-8")
        source_digests.append({"path_or_uri": "ui/request.json", "sha256": _sha256_text(request_text)})

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with EventStore(db_path) as store:
        state = Orchestrator(store).replay(run_id)
        if state.created:
            raise ContractError(
                "RUN_ALREADY_EXISTS",
                "Run already exists",
                {"run_id": run_id, "fix": "Use a new run_id"},
            )
        skipped_nodes = list(mapping.get("skipped_nodes", []))
        existing_skips = {item["node_id"] for item in skipped_nodes}
        for node_id, reason in FORMAL_SKIPS:
            if node_id not in existing_skips:
                skipped_nodes.append({"node_id": node_id, "reason": reason})
        manifest = _manifest(run_id, source_digests, execution_mode="ui-fixture")
        result = _command(
            store,
            run_id,
            "create_run",
            {
                "manifest": manifest,
                "input_mapping": mapping,
                "skipped_nodes": skipped_nodes,
            },
            actor="human",
            idempotency_key=idempotency_key,
        )
        flow = flow_projection(store, run_id)
    return {
        "created": result["created"],
        "run_id": run_id,
        "manifest_digest": manifest["manifest_digest"],
        "binding": flow["binding"],
        "input_mapping": mapping,
        "flow": flow,
        "workspace": workspace.as_posix(),
        "execution_boundary": (
            "Run created via UI; stage execution uses explicitly labeled ui-fixture "
            "(not LLM/EDA signoff evidence)"
        ),
    }


def start_ui_run(
    run_id: str,
    *,
    db_path: Path | str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    with EventStore(db_path) as store:
        if not store.list_events(run_id, 0):
            raise ContractError(
                "RUN_NOT_FOUND",
                f"Run not found: {run_id}",
                {"run_id": run_id, "fix": "Create the Run first"},
            )
        _command(
            store,
            run_id,
            "start_run",
            {},
            actor="human",
            idempotency_key=idempotency_key,
        )
        return {"run_id": run_id, "flow": flow_projection(store, run_id)}


def open_ui_gate(
    run_id: str,
    gate_id: str,
    *,
    db_path: Path | str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    with EventStore(db_path) as store:
        if not store.list_events(run_id, 0):
            raise ContractError(
                "RUN_NOT_FOUND",
                f"Run not found: {run_id}",
                {"run_id": run_id, "fix": "Create the Run first"},
            )
        _command(
            store,
            run_id,
            "open_gate",
            {"node_id": gate_id},
            actor="human",
            idempotency_key=idempotency_key,
        )
        return {
            "run_id": run_id,
            "gate": gate_id,
            "flow": flow_projection(store, run_id),
            "review": review_projection(store, run_id),
        }


def _fixture_result(run_id: str, node_id: str, attempt: int) -> dict[str, Any]:
    boundary = (
        "UI E2E fixture 执行器（非 LLM、非 EDA、非芯片签核）；仅用于 UI 状态机/投影验证"
    )
    seed = sha256_json({"run_id": run_id, "node_id": node_id, "attempt": attempt})
    digest = _sha256_text(seed)
    result: dict[str, Any] = {
        "executor": "ui-fixture",
        "fixture_not_llm": True,
        "fixture_not_eda": True,
        "boundary": boundary,
        "exit_code": 0,
        "node_id": node_id,
        "attempt": attempt,
        "metrics": {
            "wns_ns": 0.02,
            "area_um2": 1000.0,
            "drc_violations": 0,
        },
    }
    if node_id in ("S0", "S1"):
        result.update(
            provider="fixture",
            model="fixture-v1",
            agent_status="succeeded",
            note="deterministic fixture output, not LLM quality data",
        )
    if node_id in ("S4", "S15"):
        result.update(
            requirements=[
                {
                    "id": "R1",
                    "text": "UART 115200 8N1 with APB interface",
                    "version_digest": digest,
                },
                {
                    "id": "R2",
                    "text": "Reset and APB read/write behavior",
                    "version_digest": digest,
                },
            ],
            tests=[
                {"id": "T1", "label": "uart loopback", "result": "pass"},
                {"id": "T2", "label": "apb register access", "result": "pass"},
            ],
            trace_matrix=[
                {
                    "requirement_id": "R1",
                    "test_id": "T1",
                    "relation": "verified_by",
                    "version_digest": digest,
                    "test_result": "pass",
                },
                {
                    "requirement_id": "R2",
                    "test_id": "T2",
                    "relation": "verified_by",
                    "version_digest": digest,
                    "test_result": "pass",
                },
            ],
            trace_edges=[
                {"src": "R1", "dst": "T1", "relation": "verified_by", "version_digest": digest},
                {"src": "R2", "dst": "T2", "relation": "verified_by", "version_digest": digest},
            ],
        )
    if node_id in ("S6", "S14"):
        geometry_digest = f"ui-fixture-geo-{digest[:12]}"
        result.update(
            artifacts=[
                {
                    "kind": "gds",
                    "uri": f"ui-fixture/{run_id}/uart_top.gds",
                    "sha256": digest,
                    "geometry_digest": geometry_digest,
                    "size": 2048,
                    "producer": "ui-fixture",
                    "inputs": [],
                }
            ],
            layout_meta={"geometry_digest": geometry_digest, "generator": "ui-fixture"},
            drc={
                "violations": [
                    {
                        "rule_id": "ui-fixture.met1.space",
                        "severity": "warning",
                        "layer": "68/20",
                        "cell_path": "uart_top/uart_tx",
                        "geometry": {
                            "type": "bbox",
                            "x_min": 1.0,
                            "y_min": 2.0,
                            "x_max": 3.0,
                            "y_max": 4.0,
                            "unit": "um",
                        },
                        "message": "fixture DRC marker (non-EDA)",
                        "tool": "ui-fixture",
                        "checksum": f"ui-fixture-drc-{digest[:10]}",
                        "run_id": run_id,
                    }
                ]
            },
            netlist={
                "cells": [
                    {
                        "name": "uart_tx",
                        "module": "uart_tx",
                        "ports": ["clk", "rst_n", "tx"],
                        "instances": ["u0"],
                        "rtl_ref": "ui-fixture/rtl/uart_tx.v",
                    }
                ]
            },
        )
    if node_id == "S15":
        result.update(
            self_evidence_level="S0",
            reproducibility_level="R1",
            evidence_boundary=boundary,
        )
    return result


def execute_ui_stage(
    run_id: str,
    node_id: str,
    *,
    db_path: Path | str,
    payload: Mapping[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    payload = dict(payload or {})
    with EventStore(db_path) as store:
        if not store.list_events(run_id, 0):
            raise ContractError(
                "RUN_NOT_FOUND",
                f"Run not found: {run_id}",
                {"run_id": run_id, "fix": "Create the Run first"},
            )
        orchestrator = Orchestrator(store)
        state = orchestrator.replay(run_id)
        spec = orchestrator.dag.node(node_id)
        if spec.kind != "stage":
            raise ContractError(
                "NOT_A_STAGE",
                f"{node_id} is a gate; use open_gate and submit_review",
                {"field": "node_id", "fix": "Open gates and submit reviews instead"},
            )
        node = state.node_state(node_id)
        if not state.started:
            raise ContractError(
                "RUN_NOT_STARTED",
                "Run has not been started",
                {"fix": "Call /start before executing stages"},
            )
        if node.status.value not in ("PENDING", "STALE", "RUNNING"):
            raise ContractError(
                "INVALID_NODE_STATE",
                f"Node {node_id} cannot execute from {node.status.value}",
                {"field": "status", "fix": "Execute only PENDING, STALE, or RUNNING stages"},
            )
        if not state.dependencies_satisfied(node_id):
            raise ContractError(
                "DEPENDENCIES_NOT_READY",
                f"Node {node_id} has incomplete dependencies",
                {"node_id": node_id, "fix": "Complete and approve upstream nodes first"},
            )
        attempt = node.attempt + 1 if node.status.value != "RUNNING" else node.attempt
        if node.status.value != "RUNNING":
            if not node.scheduled:
                _command(
                    store,
                    run_id,
                    "schedule_node",
                    {"node_id": node_id},
                    actor="human",
                    idempotency_key=f"{idempotency_key or 'ui'}-schedule" if idempotency_key else None,
                )
            _command(
                store,
                run_id,
                "start_node",
                {"node_id": node_id},
                actor="human",
                idempotency_key=f"{idempotency_key or 'ui'}-start" if idempotency_key else None,
            )
            state = orchestrator.replay(run_id)
            node = state.node_state(node_id)
        if node.intent_event_id is None:
            intent = _command(
                store,
                run_id,
                "record_intent",
                {
                    "node_id": node_id,
                    "intent": {
                        "executor": "ui-fixture",
                        "fixture_not_llm": True,
                        "fixture_not_eda": True,
                        "command": "ui-fixture",
                        "stage": node_id,
                    },
                },
                actor="human",
                idempotency_key=f"{idempotency_key or 'ui'}-intent" if idempotency_key else None,
            )
            intent_event_id = intent["events"][0]["event_id"]
            attempt = int(intent["events"][0]["payload"].get("attempt", attempt))
        else:
            intent_event_id = node.intent_event_id
        status = str(payload.get("status") or "SUCCEEDED").upper()
        if status not in ("SUCCEEDED", "FAILED", "INCONCLUSIVE"):
            raise ContractError(
                "INVALID_RESULT_STATUS",
                "status must be SUCCEEDED, FAILED, or INCONCLUSIVE",
                {"field": "status", "fix": "Use SUCCEEDED, FAILED, or INCONCLUSIVE"},
            )
        result = payload.get("result")
        if not isinstance(result, Mapping):
            result = _fixture_result(run_id, node_id, attempt)
        else:
            result = {"executor": "ui-fixture", "fixture_not_llm": True, "fixture_not_eda": True, **dict(result)}
        error = payload.get("error")
        if status == "FAILED" and not error:
            error = f"ui-fixture injected failure at {node_id}"
        events = _command(
            store,
            run_id,
            "record_result",
            {
                "node_id": node_id,
                "status": status,
                "intent_event_id": intent_event_id,
                "result": result,
                "error": error,
            },
            actor="human",
            idempotency_key=f"{idempotency_key or 'ui'}-result" if idempotency_key else None,
        )
        return {
            "run_id": run_id,
            "node_id": node_id,
            "status": status,
            "events": [
                {
                    "event_id": event["event_id"],
                    "run_seq": event["run_seq"],
                    "type": event["type"],
                }
                for event in events["events"]
            ],
            "flow": flow_projection(store, run_id),
        }


def list_ui_runs(*, db_path: Path | str) -> list[dict[str, Any]]:
    path = Path(db_path)
    if not path.is_file():
        return []
    connection = sqlite3.connect(path)
    try:
        rows = connection.execute(
            "SELECT run_id, MAX(run_seq) AS latest_seq FROM events GROUP BY run_id ORDER BY latest_seq DESC"
        ).fetchall()
    finally:
        connection.close()
    return [{"run_id": row[0], "latest_seq": row[1]} for row in rows]
