"""Generate real M1 runtime evidence (events, Review interaction, projections)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import shlex
import shutil
import sys
from typing import Any, Sequence

import yaml

from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG
from agents import ContextItem, FixtureProvider, run_s0_pipeline
from ci.m0_flow import dag_revision, policy_revision, sha256_file
from orchestrator import EventStore, Orchestrator
from orchestrator.contracts import create_manifest
from orchestrator.input_mapping import build_input_mapping
from web.backend.projection import (
    agent_projection,
    flow_projection,
    input_mapping_projection,
    review_projection,
)

ROOT = Path(__file__).resolve().parents[1]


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


def _copy_demo_sources(workspace: Path) -> dict[str, str]:
    demo = ROOT / "demo" / "uart_apb"
    source_root = workspace / "inputs" / "source"
    (source_root / "rtl").mkdir(parents=True, exist_ok=True)
    spec_text = (demo / "spec.md").read_text(encoding="utf-8")
    (source_root / "spec.md").write_text(spec_text, encoding="utf-8")
    hashes = {"inputs/source/spec.md": sha256_file(source_root / "spec.md")}
    for rtl in sorted((demo / "rtl").glob("*.v")):
        target = source_root / "rtl" / rtl.name
        shutil.copy2(rtl, target)
        hashes[f"inputs/source/rtl/{rtl.name}"] = sha256_file(target)
    return hashes


def _manifest(
    run_id: str, workspace: Path, source_hashes: dict[str, str]
) -> dict[str, Any]:
    adapter = load_adapter_config(DEFAULT_ADAPTER_CONFIG, require_locked=True)
    pdk = yaml.safe_load(
        (ROOT / "pdk_configs/sky130a/pdk.yaml").read_text(encoding="utf-8")
    )
    return create_manifest(
        {
            "run_id": run_id,
            "input_snapshot": {
                "source_digests": [
                    {"path_or_uri": path, "sha256": digest}
                    for path, digest in sorted(source_hashes.items())
                ],
                "resolved_config": {
                    "mode": "m1-evidence",
                    "provider": "fixture",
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
            "reproduce_command": f"python -m ci.run_m1_evidence --run-id {run_id}",
            "created_at": _utc_now(),
        }
    )


def _write_json(path: Path, payload: Any) -> None:
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing evidence file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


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
    source_hashes = _copy_demo_sources(workspace)
    mapping = build_input_mapping(
        has_requirement=False, has_spec=True, has_rtl=True
    )
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        raise FileExistsError(f"Event DB already exists: {db_path}")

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

        manifest = _manifest(run_id, workspace, source_hashes)
        handle(
            "create_run",
            {"manifest": manifest, "input_mapping": mapping, "skipped_nodes": []},
        )
        handle("start_run", {})
        handle("schedule_node", {"node_id": "S0"})
        handle("start_node", {"node_id": "S0"})
        intent = handle(
            "record_intent",
            {
                "node_id": "S0",
                "intent": {
                    "agent": "spec_review",
                    "provider": "fixture",
                    "mode": mapping["s0_mode"],
                },
            },
        )
        intent_event_id = intent["events"][0]["event_id"]
        spec_text = (ROOT / "demo/uart_apb/spec.md").read_text(encoding="utf-8")
        pipeline = run_s0_pipeline(
            store=store,
            run_id=run_id,
            provider=FixtureProvider(),
            workspace=workspace,
            spec_text=spec_text,
            has_rtl=True,
            context_layers={
                "core": [ContextItem("spec", spec_text, key=True)],
                "reference": [ContextItem("old-noise-reference", "r" * 1200)],
                "history": [],
                "feedback": [],
            },
            budgets={"core": 5000, "reference": 20, "history": 500, "feedback": 2000},
            run_options={"model": "fixture-v1", "temperature": 0.0, "seed": 0},
        )
        handle(
            "record_result",
            {
                "node_id": "S0",
                "status": "SUCCEEDED",
                "intent_event_id": intent_event_id,
                "result": {
                    "provider": "fixture",
                    "note": "deterministic fixture pipeline evidence, not LLM quality data",
                    "output_path": pipeline["output_path"],
                    "source_unchanged": pipeline["source_unchanged"],
                    "agent_status": pipeline["agent_result"]["status"],
                    "output_digest": pipeline["agent_result"]["invocation"]["output_digest"],
                },
            },
        )
        handle("open_gate", {"node_id": "G1"})
        state = orch.replay(run_id)
        handle(
            "submit_review",
            {
                "gate": "G1",
                "decision": "approve_with_concern",
                "comment": "M1 evidence: spec review accepted with concern",
                "annotations": [
                    {
                        "id": "cmt-m1-1",
                        "artifact_ref": "analysis/spec_review.json",
                        "anchor": {"type": "line_range", "start": 1, "end": 3},
                        "selected_text": "fixture SpecReview summary",
                        "comment": "@agent 请为缺需求场景补充需求覆盖边界说明",
                        "kind": "suggestion",
                        "created_by": "human",
                    }
                ],
                "agent_responses": [
                    {
                        "annotation_id": "cmt-m1-1",
                        "status": "needs_human",
                        "response": "缺少需求原文属 validate_degraded 降级边界，需人工补充需求。",
                    }
                ],
                **state.binding,
            },
            actor="human",
        )
        flow = flow_projection(store, run_id)
        mapping_projection = input_mapping_projection(store, run_id)
        review = review_projection(store, run_id)
        agent = agent_projection(store, run_id)
        events = store.list_events(run_id)

    summary = {
        "schema_version": "1.0",
        "kind": "m1_runtime_evidence",
        "generated_at": _utc_now(),
        "command": _command_line(),
        "run_id": run_id,
        "db_path": db_path.as_posix(),
        "workspace": workspace.as_posix(),
        "output_dir": output_dir.as_posix(),
        "provider": "fixture",
        "provider_boundary": (
            "M1 evidence uses deterministic fixture provider (not an LLM) to prove "
            "pipeline/contract/event chains; real LLM availability is reported separately."
        ),
        "event_count": len(events),
        "event_types": sorted({event["type"] for event in events}),
        "events_non_empty": len(events) > 0,
        "input_mapping": mapping_projection,
        "flow_summary": {
            "latest_seq": flow["latest_seq"],
            "s0_status": next(node for node in flow["nodes"] if node["id"] == "S0")["status"],
            "s0_mode": flow["s0_mode"],
            "s1_mode": flow["s1_mode"],
            "g1_status": next(node for node in flow["nodes"] if node["id"] == "G1")["status"],
        },
        "review_summary": {
            "annotation_count": len(review["annotations"]),
            "directive_count": len(review["agent_directives"]),
            "unanswered_directives": review["unanswered_directives"],
            "pairs": review["pairs"],
            "gate_status": review["gates"]["G1"]["status"],
        },
        "agent_summary": agent["summary"],
        "agent_invocations": agent["invocations"],
        "spec_review_output_path": pipeline["output_path"],
        "source_unchanged": pipeline["source_unchanged"],
    }
    _write_json(output_dir / "evidence.json", summary)
    _write_json(output_dir / "input_mapping.json", mapping_projection)
    _write_json(output_dir / "flow.json", flow)
    _write_json(output_dir / "review.json", review)
    _write_json(output_dir / "agent_activity.json", agent)
    _write_json(output_dir / "events.json", events)
    if pipeline["output_path"]:
        shutil.copy2(pipeline["output_path"], output_dir / "spec_review.json")
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_m1_evidence")
    parser.add_argument("--run-id", default="m1-evidence-001")
    parser.add_argument("--db", default="runs/m1/events.sqlite3")
    parser.add_argument("--workspace", default="runs/m1/workspace")
    parser.add_argument("--output-dir", default="evidence/m1")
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
