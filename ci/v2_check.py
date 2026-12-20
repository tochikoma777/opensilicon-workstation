"""V2 checkpoint check: kill route container at S9 and resume from the S8 checkpoint."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any, Sequence

from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG
from adapters.sandbox import SandboxPolicy, build_sandbox_command
from ci.m0_flow import build_m0_manifest, prepare_workspace, sha256_file, write_json
from orchestrator import EventStore, Orchestrator, StageStatus
from orchestrator.dag import default_dag
from orchestrator.recovery import recovery_plan

ROOT = Path(__file__).resolve().parents[1]
SKIPPED = [
    {"node_id": "S0", "reason": "manual M0 spec"},
    {"node_id": "S1", "reason": "manual M0 reference RTL"},
    {"node_id": "S2'", "reason": "formal layer is optional in M0"},
    {"node_id": "S5b", "reason": "formal layer is optional in M0"},
]


def _handle(
    orch: Orchestrator,
    counter: list[int],
    run_id: str,
    command: str,
    payload: dict[str, Any],
    actor: str = "system",
) -> dict[str, Any]:
    counter[0] += 1
    return orch.handle(
        command,
        run_id=run_id,
        payload=payload,
        idempotency_key=f"{run_id}-v2-{counter[0]:04d}",
        actor=actor,
    )


def _step_id_from_dir(name: str) -> str:
    remainder = re.sub(r"^\d+-", "", name)
    if "-" not in remainder:
        return remainder.lower()
    head, tail = remainder.split("-", 1)
    return f"{head.lower()}.{tail}"


def _command(
    workspace: Path,
    pdk_root: Path,
    run_tag: str,
    state_path: str,
    *,
    from_step: str = "openroad.detailedrouting",
    kill_name: str | None = None,
) -> list[str]:
    config = load_adapter_config(DEFAULT_ADAPTER_CONFIG, require_locked=True)
    policy = SandboxPolicy.from_adapter_config(
        config, workspace=workspace.resolve(), pdk_root=pdk_root.resolve()
    )
    args = [
        "librelane",
        "--manual-pdk",
        "--pdk-root",
        "/pdk",
        "--jobs",
        "4",
        "--hide-progress-bar",
        "--run-tag",
        run_tag,
        "--from",
        from_step,
        "--with-initial-state",
        state_path,
        "/work/config.yaml",
    ]
    command = list(build_sandbox_command(policy, args))
    if kill_name:
        command = command[:2] + ["--name", kill_name] + command[2:]
    return command


def run_v2_check(
    reference_workspace: Path,
    work_dir: Path,
    pdk_root: Path,
    *,
    full_elapsed_seconds: float | None = None,
    checkpoint_after_route: bool = False,
) -> dict[str, Any]:
    if work_dir.exists():
        raise FileExistsError(f"V2 work directory already exists: {work_dir}")
    workspace = prepare_workspace(work_dir / "workspace", threads=4)
    runs_dir = reference_workspace / "runs"
    reference_dirs = [
        item
        for item in sorted(runs_dir.iterdir())
        if item.is_dir()
        and (item / "43-openroad-stamidpnr-3/state_out.json").is_file()
    ]
    if not reference_dirs:
        raise RuntimeError("No reference LibreLane run with S8 checkpoint found")
    reference_run = reference_dirs[-1]
    shutil.copytree(reference_run, workspace / "runs" / reference_run.name)
    state_path = (
        f"/work/runs/{reference_run.name}/43-openroad-stamidpnr-3/state_out.json"
    )
    steps = sorted(
        (item for item in reference_run.iterdir() if item.is_dir() and re.match(r"^\d+-", item.name)),
        key=lambda item: int(item.name.split("-", 1)[0]),
    )
    resume_from_step = "openroad.detailedrouting"
    if checkpoint_after_route:
        route_index = next(
            index
            for index, item in enumerate(steps)
            if item.name.endswith("-openroad-detailedrouting")
        )
        next_step = steps[route_index + 1]
        resume_from_step = _step_id_from_dir(next_step.name)
    if full_elapsed_seconds is None:
        timing_path = reference_workspace.parent / "timing.json"
        flow_result_path = reference_workspace.parent / "flow_result.json"
        if timing_path.is_file():
            full_elapsed_seconds = float(
                json.loads(timing_path.read_text(encoding="utf-8"))[
                    "flow_elapsed_seconds"
                ]
            )
        elif flow_result_path.is_file():
            full_elapsed_seconds = float(
                json.loads(flow_result_path.read_text(encoding="utf-8"))[
                    "elapsed_seconds"
                ]
            )
    run_id = f"v2-check-{reference_run.name}"
    manifest = build_m0_manifest(run_id, workspace, threads=4)
    db_path = work_dir / "events.sqlite3"
    kill_tag = "v2-kill"
    resume_tag = "v2-resume"
    kill_name = "osw-v2-s9-kill"
    counter = [0]
    kill_log = work_dir / "kill.log"
    resume_log = work_dir / "resume.log"
    resume_elapsed = None
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        _handle(
            orch,
            counter,
            run_id,
            "create_run",
            {"manifest": manifest, "skipped_nodes": SKIPPED},
        )
        _handle(orch, counter, run_id, "start_run", {})
        dag = default_dag()
        for node_id in dag.topological_order:
            if node_id == "S9":
                break
            spec = dag.node(node_id)
            if any(item["node_id"] == node_id for item in SKIPPED):
                continue
            if spec.kind == "gate":
                _handle(orch, counter, run_id, "open_gate", {"node_id": node_id})
                state = orch.replay(run_id)
                _handle(
                    orch,
                    counter,
                    run_id,
                    "submit_review",
                    {"gate": node_id, "decision": "approve", **state.binding},
                    actor="ci-bot",
                )
                continue
            _handle(orch, counter, run_id, "schedule_node", {"node_id": node_id})
            _handle(orch, counter, run_id, "start_node", {"node_id": node_id})
            _handle(
                orch,
                counter,
                run_id,
                "record_intent",
                {"node_id": node_id, "intent": {"source": "reference-prefix"}},
            )
            _handle(
                orch,
                counter,
                run_id,
                "record_result",
                {"node_id": node_id, "status": "SUCCEEDED", "result": {"source": "reference-prefix"}},
            )
        _handle(orch, counter, run_id, "schedule_node", {"node_id": "S9"})
        _handle(orch, counter, run_id, "start_node", {"node_id": "S9"})
        kill_command = _command(
            workspace,
            pdk_root,
            kill_tag,
            state_path,
            kill_name=kill_name,
        )
        intent = _handle(
            orch,
            counter,
            run_id,
            "record_intent",
            {"node_id": "S9", "intent": {"command": kill_command}},
        )
        intent_id = intent["events"][0]["event_id"]
        process = subprocess.Popen(
            kill_command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        kill_run_dir = workspace / "runs" / kill_tag
        killed = False
        deadline = time.time() + 90
        while time.time() < deadline:
            route_dirs = list(kill_run_dir.glob("*-openroad-detailedrouting"))
            if checkpoint_after_route:
                ready = bool(
                    route_dirs and (route_dirs[0] / "state_out.json").is_file()
                )
            else:
                ready = bool(route_dirs)
            if ready:
                subprocess.run(
                    ["docker", "kill", kill_name],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                killed = True
                break
            if process.poll() is not None:
                break
            time.sleep(0.2)
        output, _ = process.communicate(timeout=30)
        kill_log.write_text(output, encoding="utf-8")
        kill_returncode = process.returncode
        recovery = recovery_plan(store, run_id)
        _handle(
            orch,
            counter,
            run_id,
            "record_result",
            {
                "node_id": "S9",
                "status": "FAILED",
                "intent_event_id": intent_id,
                "error": "S9 container killed during route; resume from S8 checkpoint",
            },
        )
        invalidated = _handle(
            orch,
            counter,
            run_id,
            "invalidate_node",
            {"node_id": "S9", "reason": "resume after S9 container kill"},
        )
        stale_state = invalidated["state"]
        stale_nodes = sorted(
            node_id
            for node_id, node in stale_state.nodes.items()
            if node.status == StageStatus.STALE
        )
        skipped_preserved = all(
            stale_state.nodes[node_id].status == StageStatus.SKIPPED
            for node_id in ("S0", "S1", "S2'", "S5b")
        )
        _handle(orch, counter, run_id, "schedule_node", {"node_id": "S9"})
        _handle(orch, counter, run_id, "start_node", {"node_id": "S9"})
        if checkpoint_after_route:
            kill_route = next(kill_run_dir.glob("*-openroad-detailedrouting"))
            resume_state_path = (
                f"/work/runs/{kill_tag}/{kill_route.name}/state_out.json"
            )
        else:
            resume_state_path = state_path
        resume_command = _command(
            workspace,
            pdk_root,
            resume_tag,
            resume_state_path,
            from_step=resume_from_step,
        )
        resume_intent = _handle(
            orch,
            counter,
            run_id,
            "record_intent",
            {"node_id": "S9", "intent": {"command": resume_command}},
        )
        started = time.time()
        resume = subprocess.run(
            resume_command,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        resume_elapsed = time.time() - started
        resume_log.write_text(
            resume.stdout + "\n--- STDERR ---\n" + resume.stderr,
            encoding="utf-8",
        )
        gds = workspace / "runs" / resume_tag / "final/gds/uart_top.gds"
        metric_file = workspace / "runs" / resume_tag / "final/metrics.json"
        metrics = (
            json.loads(metric_file.read_text(encoding="utf-8"))
            if metric_file.is_file()
            else {}
        )
        resume_ok = (
            resume.returncode == 0
            and gds.is_file()
            and metrics.get("design__lvs_error__count") == 0
            and metrics.get("magic__drc_error__count") == 0
            and metrics.get("klayout__drc_error__count") == 0
        )
        _handle(
            orch,
            counter,
            run_id,
            "record_result",
            {
                "node_id": "S9",
                "status": "SUCCEEDED" if resume_ok else "FAILED",
                "intent_event_id": resume_intent["events"][0]["event_id"],
                "result": {
                    "resume_returncode": resume.returncode,
                    "resume_elapsed_seconds": resume_elapsed,
                    "gds": str(gds.relative_to(workspace)) if gds.is_file() else None,
                    "metrics": {
                        key: metrics.get(key)
                        for key in (
                            "design__lvs_error__count",
                            "magic__drc_error__count",
                            "klayout__drc_error__count",
                            "timing__setup__ws",
                            "design__xor_difference__count",
                        )
                    },
                },
            },
        )
        after_state = orch.replay(run_id)
        report = {
            "status": "pass" if killed and resume_ok else "fail",
            "killed_container": killed,
            "kill_returncode": kill_returncode,
            "recovery_required_before_result": recovery["requires_reconciliation"],
            "recovery_pending_node": recovery["pending_intents"][0]["node_id"]
            if recovery["pending_intents"]
            else None,
            "stale_nodes": stale_nodes,
            "skipped_preserved": skipped_preserved,
            "resume_returncode": resume.returncode,
            "resume_ok": resume_ok,
            "checkpoint_after_route": checkpoint_after_route,
            "resume_from_step": resume_from_step,
            "resume_state": resume_state_path,
            "resume_elapsed_seconds": resume_elapsed,
            "reference_full_elapsed_seconds": full_elapsed_seconds,
            "resume_to_full_ratio": (
                resume_elapsed / full_elapsed_seconds
                if full_elapsed_seconds
                else None
            ),
            "threshold_under_0_40_met": bool(
                full_elapsed_seconds and resume_elapsed < full_elapsed_seconds * 0.4
            ),
            "s9_attempt": after_state.nodes["S9"].attempt,
            "s9_status": after_state.nodes["S9"].status.value,
            "gds_sha256": sha256_file(gds) if gds.is_file() else None,
            "resume_log": str(resume_log),
        }
    write_json(work_dir / "report.json", report)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.v2_check")
    parser.add_argument("--reference-workspace", required=True)
    parser.add_argument("--work-dir", default="runs/v2-check")
    parser.add_argument("--pdk-root", default="pdk")
    parser.add_argument("--full-elapsed-seconds", type=float)
    parser.add_argument("--checkpoint-after-route", action="store_true")
    args = parser.parse_args(argv)
    report = run_v2_check(
        Path(args.reference_workspace).resolve(),
        Path(args.work_dir).resolve(),
        Path(args.pdk_root).resolve(),
        full_elapsed_seconds=args.full_elapsed_seconds,
        checkpoint_after_route=args.checkpoint_after_route,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
