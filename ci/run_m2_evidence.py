"""Generate real M2 runtime evidence: FixLoop, noise discipline, Compare, Diagnostics, Layout.

The NoiseProfile used here is an explicitly labeled fixture contract-test profile
(not a real T calibration). Real T calibration is reported separately and V3
stays not passed until measured.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import shlex
import sys
from typing import Any, Sequence

import yaml

from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG
from ci.m0_flow import dag_revision, policy_revision
from orchestrator import EventStore, Orchestrator
from orchestrator.contracts import create_manifest
from orchestrator.formal import formal_layer_projection
from web.backend.layout import layout_projection
from web.backend.projection import (
    compare_projection,
    diagnostics_projection,
    flow_projection,
)

ROOT = Path(__file__).resolve().parents[1]

FIXTURE_NOISE_PROFILE = {
    "design_id": "uart_apb",
    "pdk_id": "sky130a",
    "method": "fixture-contract-test paired>=11 (NOT real T calibration)",
    "n_runs": 11,
    "calibrated": True,
    "source_ref": "fixture-contract-test",
    "boundary": (
        "fixture contract-test NoiseProfile（明确非真实 T 标定）；"
        "真实 uart_apb×SKY130A ≥11 次配对运行标定另行记录，未完成前 V3 不通过"
    ),
    "profiles": [
        {
            "metric": "wns_ns",
            "T_low": -0.05,
            "T_high": 0.05,
            "seed_set_ref": "fixture-seed-1",
            "n_runs": 11,
        },
        {
            "metric": "area_um2",
            "T_low": -50.0,
            "T_high": 50.0,
            "seed_set_ref": "fixture-seed-1",
            "n_runs": 11,
        },
    ],
}


def _command_line() -> str:
    argv = list(getattr(sys, "orig_argv", []))
    if argv:
        return shlex.join(argv)
    return shlex.join(["python", *sys.argv])


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _manifest(run_id: str) -> dict[str, Any]:
    adapter = load_adapter_config(DEFAULT_ADAPTER_CONFIG, require_locked=True)
    pdk = yaml.safe_load(
        (ROOT / "pdk_configs/sky130a/pdk.yaml").read_text(encoding="utf-8")
    )
    return create_manifest(
        {
            "run_id": run_id,
            "input_snapshot": {
                "source_digests": [
                    {
                        "path_or_uri": "demo/uart_apb/spec.md",
                        "sha256": "1" * 64,
                    }
                ],
                "resolved_config": {
                    "mode": "m2-evidence",
                    "rule_set": "fixture-default",
                    "threads": 1,
                },
                "dag_revision": dag_revision(),
                "policy_revision": policy_revision(),
                "pdk": {"id": pdk["id"], "digest": pdk["digest"]},
                "tools": [
                    {
                        "name": adapter.name,
                        "version_commit": adapter.version_pin or "unknown",
                        "image_digest": adapter.image_digest or "unknown",
                    }
                ],
                "environment": {
                    "threads": 1,
                    "cpu_arch": platform.machine() or "unknown",
                    "build": f"python-{platform.python_version()}",
                    "seed_set": [1],
                    "env_allowlist": [],
                },
                "llm": {"mode": "disabled"},
            },
            "parent_run_id": None,
            "retry_of": None,
            "approvals": [],
            "reproduce_command": f"python -m ci.run_m2_evidence --run-id {run_id}",
            "created_at": _utc_now(),
        }
    )


def _write_text(path: Path, content: str) -> None:
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing evidence file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _write_json(path: Path, payload: Any) -> None:
    _write_text(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def _layout_result(attempt: int = 1) -> dict[str, Any]:
    return {
        "exit_code": 0,
        "metrics": {"area_um2": 1000.0, "drc_violations": 1},
        "artifacts": [
            {
                "kind": "gds",
                "uri": "objects/gds/m2-evidence.gds",
                "sha256": "2" * 64,
                "geometry_digest": "m2-geo-001",
                "size": 2048,
                "producer": "S14",
                "inputs": [],
            }
        ],
        "drc": {
            "violations": [
                {
                    "rule_id": "met1.space",
                    "severity": "error",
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
                    "message": "met1 spacing violation",
                    "tool": "klayout",
                    "checksum": f"drc-checksum-{attempt}",
                    "run_id": "m2-evidence-001",
                }
            ]
        },
        "netlist": {
            "cells": [
                {
                    "name": "uart_tx",
                    "module": "uart_tx",
                    "ports": ["clk", "rst_n", "tx"],
                    "instances": ["u0"],
                    "rtl_ref": "demo/uart_apb/rtl/uart_tx.v",
                }
            ]
        },
    }


def run_evidence(
    *,
    run_id: str,
    db_path: Path,
    workspace: Path,
    output_dir: Path,
) -> dict[str, Any]:
    if workspace.exists():
        raise FileExistsError(f"Workspace already exists: {workspace}")
    workspace.mkdir(parents=True)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        raise FileExistsError(f"Event DB already exists: {db_path}")
    skipped = ("S0", "S1", "S2'", "S5b")
    skip_reasons = {
        "S0": "M2 evidence starts from physical flow (manual S0 skip)",
        "S1": "M2 evidence uses reference RTL (manual S1 skip)",
        "S2'": "未获得 + 原因：kepler-formal not_adopted / sby,yosys not_installed（D17 B-3 默认 not_enabled）",
        "S5b": "未获得 + 原因：kepler-formal not_adopted / sby,yosys not_installed（D17 B-3 默认 not_enabled）",
    }
    layout_payload = _layout_result()
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        counter = 0

        def handle(command: str, payload: dict[str, Any], actor: str = "system") -> dict[str, Any]:
            nonlocal counter
            counter += 1
            return orch.handle(
                command,
                run_id=run_id,
                payload=payload,
                idempotency_key=f"{run_id}-cmd-{counter:03d}",
                actor=actor,
            )

        handle(
            "create_run",
            {
                "manifest": _manifest(run_id),
                "skipped_nodes": [
                    {"node_id": node_id, "reason": skip_reasons[node_id]}
                    for node_id in skipped
                ],
                "fix_loop_policy": {"auto_rounds": 1, "manual_rounds": 2},
            },
        )
        handle("start_run", {})
        handle(
            "record_noise_profile",
            {"noise_profile": FIXTURE_NOISE_PROFILE},
        )

        def approve_gate(gate: str) -> None:
            handle("open_gate", {"node_id": gate})
            state = orch.replay(run_id)
            handle(
                "submit_review",
                {
                    "gate": gate,
                    "decision": "approve",
                    "comment": "M2 evidence golden approval (fixture)",
                    **state.binding,
                },
                actor="ci-bot",
            )

        def execute_stage(
            node_id: str,
            status: str = "SUCCEEDED",
            result: dict[str, Any] | None = None,
        ) -> None:
            handle("schedule_node", {"node_id": node_id})
            handle("start_node", {"node_id": node_id})
            handle(
                "record_intent",
                {"node_id": node_id, "intent": {"command": "librelane", "stage": node_id}},
            )
            handle(
                "record_result",
                {
                    "node_id": node_id,
                    "status": status,
                    "result": result or {"exit_code": 0 if status == "SUCCEEDED" else 1},
                },
            )

        for node_id in orch.dag.topological_order:
            if node_id == "S9":
                execute_stage(
                    "S9",
                    "FAILED",
                    {
                        "exit_code": 1,
                        "metrics": {
                            "wns_ns": -0.20,
                            "area_um2": 1000.0,
                            "drc_violations": 1,
                        },
                    },
                )
                break
            if node_id in skipped:
                continue
            spec = orch.dag.node(node_id)
            if spec.kind == "gate":
                approve_gate(node_id)
            elif node_id == "S6":
                execute_stage("S6", "SUCCEEDED", layout_payload)
            else:
                execute_stage(node_id)

        suppressed = handle(
            "request_back_edge",
            {
                "from_node": "S9",
                "to_node": "S5",
                "reason": "M2 evidence: WNS delta inside fixture T -> must suppress",
                "metrics": [
                    {
                        "metric": "wns_ns",
                        "baseline": -0.18,
                        "current": -0.20,
                        "threshold": 0.0,
                        "direction": "higher_is_better",
                    }
                ],
            },
        )
        back_edge = handle(
            "request_back_edge",
            {
                "from_node": "S9",
                "to_node": "S5",
                "reason": "M2 evidence: WNS -0.10ns outside fixture T",
                "metrics": [
                    {
                        "metric": "wns_ns",
                        "baseline": -0.10,
                        "current": -0.20,
                        "threshold": 0.0,
                        "direction": "higher_is_better",
                    }
                ],
            },
        )
        diagnosis = handle(
            "record_diagnosis",
            {
                "node_id": "S9",
                "error": "route/STA violation outside fixture T",
                "metrics": [
                    {
                        "metric": "wns_ns",
                        "baseline": -0.18,
                        "current": -0.20,
                        "threshold": 0.0,
                        "direction": "higher_is_better",
                    }
                ],
            },
        )
        # Re-run after the back edge so S9 has a second attempt for Compare.
        execute_stage("S5", "SUCCEEDED", {"exit_code": 0})
        approve_gate("G4")
        execute_stage("S6", "SUCCEEDED", layout_payload)
        approve_gate("G5")
        for node_id in ("S7", "S8"):
            execute_stage(node_id, "SUCCEEDED")
        execute_stage(
            "S9",
            "SUCCEEDED",
            {
                "exit_code": 0,
                "metrics": {
                    "wns_ns": -0.17,
                    "area_um2": 1000.0,
                    "drc_violations": 1,
                },
            },
        )
        flow = flow_projection(store, run_id)
        compare = compare_projection(store, run_id, node_id="S9")
        diagnostics = diagnostics_projection(store, run_id)
        layout = layout_projection(store, run_id)
        events = store.list_events(run_id)
        state = orch.replay(run_id)
        formal = formal_layer_projection(events, state)

    summary = {
        "schema_version": "1.0",
        "kind": "m2_runtime_evidence",
        "generated_at": _utc_now(),
        "command": _command_line(),
        "run_id": run_id,
        "db_path": db_path.as_posix(),
        "workspace": workspace.as_posix(),
        "output_dir": output_dir.as_posix(),
        "event_count": len(events),
        "event_types": sorted({event["type"] for event in events}),
        "events_non_empty": len(events) > 0,
        "fixture_noise_profile_boundary": FIXTURE_NOISE_PROFILE["boundary"],
        "v3_status": "not_passed",
        "noise_profile": state.latest_noise_profile(),
        "fix_loop": {
            "iterations": state.fix_loop_iterations,
            "back_edges": state.back_edges,
            "noise_suppressed_count": len(state.noise_suppressed),
            "noise_suppressed_events": state.noise_suppressed,
            "s9_attempts": state.nodes["S9"].attempt,
            "s5_status": state.nodes["S5"].status.value,
            "s9_status": state.nodes["S9"].status.value,
            "suppressed_request_source": suppressed["events"][-1]["type"],
            "back_edge_event_types": [event["type"] for event in back_edge["events"]],
        },
        "diagnosis": {
            "event_types": [event["type"] for event in diagnosis["events"]],
            "recorded_count": len(diagnostics["diagnoses"]),
            "latest_summary": diagnostics["diagnoses"][-1]["summary"]
            if diagnostics["diagnoses"]
            else None,
            "noise_context": diagnostics["diagnoses"][-1]["noise_context"]
            if diagnostics["diagnoses"]
            else None,
        },
        "compare": {
            "mode": compare["mode"],
            "comparable": compare["comparable"],
            "T_calibrated": compare["T_calibrated"],
            "metrics": compare["metrics"],
            "attempts": compare["attempts"],
        },
        "layout": {
            "status": layout["status"],
            "geometry_digest": layout["geometry_digest"],
            "drc_count": layout["drc"]["count"],
            "cache_key": layout["tile_plan"]["cache_key"],
            "renderer_authority": layout["renderer"]["authority"],
            "coordinate_policy": layout["coordinate_policy"],
        },
        "formal": formal,
        "flow_summary": {
            "latest_seq": flow["latest_seq"],
            "s5_status": next(node for node in flow["nodes"] if node["id"] == "S5")["status"],
            "s9_status": next(node for node in flow["nodes"] if node["id"] == "S9")["status"],
            "s9_attempt": next(node for node in flow["nodes"] if node["id"] == "S9")["attempt"],
        },
    }
    _write_json(output_dir / "evidence.json", summary)
    _write_json(output_dir / "events.json", events)
    _write_json(output_dir / "flow.json", flow)
    _write_json(output_dir / "noise.json", {
        "noise_profile": state.latest_noise_profile(),
        "fixture_boundary": FIXTURE_NOISE_PROFILE["boundary"],
    })
    _write_json(output_dir / "fix_loop.json", summary["fix_loop"])
    _write_json(output_dir / "diagnostics.json", diagnostics)
    _write_json(output_dir / "layout.json", layout)
    _write_json(output_dir / "compare.json", compare)
    _write_text(output_dir / "compare.md", compare["markdown"])
    _write_json(output_dir / "formal.json", formal)
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_m2_evidence")
    parser.add_argument("--run-id", default="m2-evidence-001")
    parser.add_argument("--db", default="runs/m2/events.sqlite3")
    parser.add_argument("--workspace", default="runs/m2/workspace")
    parser.add_argument("--output-dir", default="evidence/m2")
    args = parser.parse_args(argv)
    summary = run_evidence(
        run_id=args.run_id,
        db_path=Path(args.db),
        workspace=Path(args.workspace),
        output_dir=Path(args.output_dir),
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
