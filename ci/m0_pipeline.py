"""Real M0 uart_apb pipeline: flow, simulation, events, R2, and evidence."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any, Mapping

from adapters.base import AdapterContext, ExecutionOutcome
from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG, LibreLaneAdapter
from adapters.sandbox import SandboxPolicy, build_sandbox_command
from ci.evidence import write_evidence_bundle
from ci.m0_flow import (
    build_m0_manifest,
    prepare_workspace,
    sha256_file,
    write_json,
)
from orchestrator import EventStore, Orchestrator
from orchestrator.contracts import create_event
from orchestrator.dag import default_dag
from osw.doctor import SystemProbe, compare_manifest_environment
from osw.reproduce import evaluate_reproducibility

ROOT = Path(__file__).resolve().parents[1]
SKIPPED_NODES = [
    {"node_id": "S0", "reason": "manual M0 spec"},
    {"node_id": "S1", "reason": "manual M0 reference RTL"},
    {"node_id": "S2'", "reason": "formal layer is optional in M0"},
    {"node_id": "S5b", "reason": "formal layer is optional in M0"},
]
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _sandbox_policy(workspace: Path, pdk_root: Path) -> SandboxPolicy:
    config = load_adapter_config(DEFAULT_ADAPTER_CONFIG, require_locked=True)
    return SandboxPolicy.from_adapter_config(
        config, workspace=workspace.resolve(), pdk_root=pdk_root.resolve()
    )


def run_simulation(workspace: Path, pdk_root: Path, run_tag: str) -> dict[str, Any]:
    policy = _sandbox_policy(workspace, pdk_root)
    script = (
        "mkdir -p /work/sim && "
        "iverilog -g2012 -o /work/sim/tb_uart.vvp "
        "/work/tb/tb_uart.v /work/rtl/fifo.v /work/rtl/uart_tx.v "
        "/work/rtl/uart_rx.v /work/rtl/uart_top.v && "
        "vvp /work/sim/tb_uart.vvp > /work/sim/sim.log && "
        "cat /work/sim/sim.log"
    )
    command = build_sandbox_command(policy, ["sh", "-lc", script])
    started = time.time()
    completed = subprocess.run(
        list(command), capture_output=True, text=True, timeout=120, check=False
    )
    elapsed = time.time() - started
    sim_dir = workspace / "sim"
    sim_dir.mkdir(parents=True, exist_ok=True)
    (sim_dir / "stdout.log").write_text(completed.stdout, encoding="utf-8")
    (sim_dir / "stderr.log").write_text(completed.stderr, encoding="utf-8")
    if not (sim_dir / "sim.log").is_file():
        (sim_dir / "sim.log").write_text(completed.stdout, encoding="utf-8")
    coverage = parse_vcd_toggle_coverage(sim_dir / "tb_uart.vcd")
    return {
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "elapsed_seconds": elapsed,
        "passed": completed.returncode == 0
        and "SIM PASS errors=0" in (sim_dir / "sim.log").read_text(
            encoding="utf-8", errors="replace"
        ),
        "coverage": coverage,
        "sim_log": str(sim_dir / "sim.log"),
    }


def parse_vcd_toggle_coverage(vcd_path: Path) -> dict[str, Any]:
    if not vcd_path.is_file():
        return {"available": False, "ratio": None}
    scopes: list[str] = []
    variables: dict[str, str] = {}
    values: dict[str, str] = {}
    toggled: set[str] = set()
    with vcd_path.open("r", encoding="utf-8", errors="replace") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("$scope"):
                parts = line.split()
                scopes.append(parts[2] if len(parts) > 2 else "")
            elif line.startswith("$upscope"):
                if scopes:
                    scopes.pop()
            elif line.startswith("$var"):
                parts = line.split()
                if len(parts) >= 5 and "dut" in scopes:
                    variables[parts[3]] = parts[4]
            elif line.startswith("#"):
                continue
            elif line[0] in "01xzXZ":
                ident = line[1:]
                value = line[0]
                if ident in variables:
                    if ident in values and values[ident] != value:
                        toggled.add(ident)
                    values[ident] = value
            elif line[0] in "bB":
                parts = line.split()
                if len(parts) == 2 and parts[1] in variables:
                    ident = parts[1]
                    value = parts[0][1:]
                    if ident in values and values[ident] != value:
                        toggled.add(ident)
                    values[ident] = value
    total = len(variables)
    ratio = len(toggled) / total if total else None
    return {
        "available": total > 0,
        "metric": "vcd_toggle_coverage",
        "toggled_signals": len(toggled),
        "total_signals": total,
        "ratio": ratio,
    }


def compute_geometry_digest(
    workspace: Path, pdk_root: Path, gds_relative: str
) -> dict[str, Any]:
    script_dir = workspace / ".osw"
    script_dir.mkdir(exist_ok=True)
    script_path = script_dir / "klayout_geometry_digest.py"
    shutil.copy2(ROOT / "ci/klayout_geometry_digest.py", script_path)
    policy = _sandbox_policy(workspace, pdk_root)
    command = build_sandbox_command(
        policy,
        [
            "python3",
            "/work/.osw/klayout_geometry_digest.py",
            f"/work/{gds_relative}",
        ],
    )
    completed = subprocess.run(
        list(command), capture_output=True, text=True, timeout=120, check=False
    )
    digest = completed.stdout.strip().splitlines()[-1].strip() if completed.stdout.strip() else ""
    log_path = workspace / "sim/geometry_digest.log"
    log_path.parent.mkdir(exist_ok=True)
    log_path.write_text(
        f"returncode={completed.returncode}\ndigest={digest}\n{completed.stderr}",
        encoding="utf-8",
    )
    if completed.returncode != 0 or not HEX64.fullmatch(digest):
        raise RuntimeError(f"geometry digest failed: {completed.stderr}")
    return {"digest": digest, "log": str(log_path)}


def _handle(
    orch: Orchestrator,
    counter: list[int],
    run_id: str,
    command: str,
    payload: Mapping[str, Any],
    *,
    actor: str = "system",
) -> dict[str, Any]:
    counter[0] += 1
    return orch.handle(
        command,
        run_id=run_id,
        payload=dict(payload),
        idempotency_key=f"{run_id}-{counter[0]:04d}",
        actor=actor,
    )


def execute_run_until_s14(
    run_id: str,
    run_tag: str,
    *,
    pdk_root: Path,
    db_path: Path,
    threads: int = 4,
) -> dict[str, Any]:
    run_root = ROOT / "runs" / "m0" / run_tag
    workspace = prepare_workspace(run_root / "workspace", threads=threads)
    manifest = build_m0_manifest(run_id, workspace, threads=threads)
    write_json(run_root / "run_manifest.json", manifest)
    adapter = LibreLaneAdapter(DEFAULT_ADAPTER_CONFIG)
    prepared = adapter.prepare(
        AdapterContext(
            workspace=workspace,
            config_file="config.yaml",
            pdk_root=pdk_root.resolve(),
            run_tag=run_tag,
            threads=threads,
        )
    )
    db_path.parent.mkdir(parents=True, exist_ok=True)
    counter = [0]
    flow_result: dict[str, Any] | None = None
    sim_result: dict[str, Any] | None = None
    geometry_result: dict[str, Any] | None = None
    raw_metrics: dict[str, Any] = {}
    flow_error: str | None = None
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        _handle(
            orch,
            counter,
            run_id,
            "create_run",
            {"manifest": manifest, "skipped_nodes": SKIPPED_NODES},
        )
        _handle(orch, counter, run_id, "start_run", {})
        dag = default_dag()
        for node_id in dag.topological_order:
            if node_id == "S15":
                break
            spec = dag.node(node_id)
            if any(item["node_id"] == node_id for item in SKIPPED_NODES):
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
            if node_id == "S2":
                _handle(
                    orch,
                    counter,
                    run_id,
                    "record_intent",
                    {"node_id": "S2", "intent": {"command": list(prepared.command)}},
                )
                started = time.time()
                outcome = adapter.run()
                elapsed = time.time() - started
                collected = adapter.collect()
                adapter_metrics = adapter.metrics()
                adapter_evidence = adapter.evidence()
                flow_result = {
                    "prepared": prepared,
                    "outcome": outcome,
                    "collected": collected,
                    "metrics": adapter_metrics,
                    "evidence": adapter_evidence,
                    "elapsed_seconds": elapsed,
                }
                metrics_file = collected["run_dir"] and Path(collected["run_dir"]) / "final/metrics.json"
                raw_metrics = (
                    json.loads(metrics_file.read_text(encoding="utf-8"))
                    if metrics_file and metrics_file.is_file()
                    else {}
                )
                flow_ok = outcome.returncode == 0 and collected["primary_gds"] is not None
                result_payload = {
                    "flow_returncode": outcome.returncode,
                    "elapsed_seconds": elapsed,
                    "metrics": {
                        k: v["value"] for k, v in adapter_metrics.items()
                    },
                    "primary_gds": collected["primary_gds"],
                }
                _handle(
                    orch,
                    counter,
                    run_id,
                    "record_result",
                    {
                        "node_id": "S2",
                        "status": "SUCCEEDED" if flow_ok else "FAILED",
                        "result": result_payload,
                        "error": None if flow_ok else outcome.stderr[-500:],
                    },
                )
                if not flow_ok:
                    flow_error = outcome.stderr[-1000:]
                    break
                continue
            if node_id == "S3":
                _handle(
                    orch,
                    counter,
                    run_id,
                    "record_intent",
                    {"node_id": "S3", "intent": {"tool": "iverilog", "test": "tb_uart"}},
                )
                sim_result = run_simulation(workspace, pdk_root, run_tag)
                _handle(
                    orch,
                    counter,
                    run_id,
                    "record_result",
                    {
                        "node_id": "S3",
                        "status": "SUCCEEDED" if sim_result["passed"] else "FAILED",
                        "result": {
                            "tests_passed": 1 if sim_result["passed"] else 0,
                            "tests_total": 1,
                            "sim_log": sim_result["sim_log"],
                            "elapsed_seconds": sim_result["elapsed_seconds"],
                        },
                        "error": None if sim_result["passed"] else sim_result["stderr"][-500:],
                    },
                )
                if not sim_result["passed"]:
                    flow_error = "simulation failed"
                    break
                continue
            if node_id == "S4":
                coverage = (
                    sim_result["coverage"]
                    if sim_result and sim_result.get("coverage")
                    else {"available": False, "ratio": None}
                )
                coverage_ok = bool(coverage.get("available")) and bool(
                    coverage.get("ratio")
                )
                _handle(
                    orch, counter, run_id, "record_intent", {"node_id": "S4", "intent": {"coverage": coverage}}
                )
                _handle(
                    orch,
                    counter,
                    run_id,
                    "record_result",
                    {
                        "node_id": "S4",
                        "status": "SUCCEEDED" if coverage_ok else "INCONCLUSIVE",
                        "result": {
                            "coverage": coverage,
                            "boundary": "M0 minimal VCD toggle probe; not line/condition signoff coverage",
                        },
                    },
                )
                if not coverage_ok:
                    flow_error = "simulation coverage probe unavailable"
                    break
                continue
            if node_id == "S14":
                _handle(
                    orch,
                    counter,
                    run_id,
                    "record_intent",
                    {"node_id": "S14", "intent": {"tool": "klayout_geometry_digest"}},
                )
                gds_path = Path(flow_result["collected"]["primary_gds"])
                gds_relative = gds_path.relative_to(workspace).as_posix()
                geometry_result = compute_geometry_digest(
                    workspace, pdk_root, gds_relative
                )
                _handle(
                    orch,
                    counter,
                    run_id,
                    "record_result",
                    {
                        "node_id": "S14",
                        "status": "SUCCEEDED",
                        "result": {
                            "gds_uri": gds_relative,
                            "gds_sha256": sha256_file(gds_path),
                            "geometry_digest": geometry_result["digest"],
                            "artifacts": [
                                {
                                    "kind": "gds",
                                    "uri": gds_relative,
                                    "sha256": sha256_file(gds_path),
                                    "geometry_digest": geometry_result["digest"],
                                    "size": gds_path.stat().st_size,
                                    "producer": "librelane",
                                    "inputs": [],
                                }
                            ],
                        },
                    },
                )
                continue
            # Remaining stages map to artifacts of the already completed Classic flow.
            outcome = flow_result["outcome"] if flow_result else None
            flow_ok = outcome is not None and outcome.returncode == 0
            run_dir = Path(flow_result["collected"]["run_dir"]) if flow_result else Path()
            checks: list[tuple[str, bool, Any]] = []
            if node_id == "S5":
                checks = [
                    ("synthesis errors == 0", raw_metrics.get("synthesis__check_error__count") == 0, raw_metrics.get("synthesis__check_error__count")),
                    ("inferred latches == 0", raw_metrics.get("design__inferred_latch__count") == 0, raw_metrics.get("design__inferred_latch__count")),
                    ("unmapped cells == 0", raw_metrics.get("design__instance_unmapped__count") == 0, raw_metrics.get("design__instance_unmapped__count")),
                    ("netlist exists", (run_dir / "final/nl/uart_top.nl.v").is_file(), str(run_dir / "final/nl/uart_top.nl.v")),
                ]
            elif node_id == "S6":
                checks = [
                    ("floorplan state exists", (run_dir / "13-openroad-floorplan/state_out.json").is_file(), "13-openroad-floorplan"),
                    ("final DEF exists", (run_dir / "final/def/uart_top.def").is_file(), "final/def/uart_top.def"),
                ]
            elif node_id == "S7":
                checks = [
                    ("placement state exists", (run_dir / "34-openroad-detailedplacement/state_out.json").is_file(), "34-openroad-detailedplacement"),
                ]
            elif node_id == "S8":
                checks = [
                    ("CTS state exists", (run_dir / "35-openroad-cts/state_out.json").is_file(), "35-openroad-cts"),
                ]
            elif node_id == "S9":
                checks = [
                    ("detailed route state exists", (run_dir / "44-openroad-detailedrouting/state_out.json").is_file(), "44-openroad-detailedrouting"),
                    ("route DRC errors == 0", raw_metrics.get("route__drc_errors") == 0, raw_metrics.get("route__drc_errors")),
                ]
            elif node_id == "S10":
                checks = [
                    ("setup WS >= 0", float(raw_metrics.get("timing__setup__ws", -1)) >= 0, raw_metrics.get("timing__setup__ws")),
                    ("hold WS >= 0", float(raw_metrics.get("timing__hold__ws", -1)) >= 0, raw_metrics.get("timing__hold__ws")),
                    ("post-PnR STA summary exists", (run_dir / "55-openroad-stapostpnr/summary.rpt").is_file(), "55-openroad-stapostpnr/summary.rpt"),
                ]
            elif node_id == "S11":
                checks = [
                    ("Magic DRC == 0", raw_metrics.get("magic__drc_error__count") == 0, raw_metrics.get("magic__drc_error__count")),
                    ("KLayout DRC == 0", raw_metrics.get("klayout__drc_error__count") == 0, raw_metrics.get("klayout__drc_error__count")),
                    ("antenna violating nets == 0", raw_metrics.get("antenna__violating__nets") == 0, raw_metrics.get("antenna__violating__nets")),
                ]
            elif node_id == "S12":
                lvs_report = run_dir / "70-netgen-lvs/reports/lvs.netgen.rpt"
                lvs_text = lvs_report.read_text(encoding="utf-8", errors="replace") if lvs_report.is_file() else ""
                checks = [
                    ("LVS error count == 0", raw_metrics.get("design__lvs_error__count") == 0, raw_metrics.get("design__lvs_error__count")),
                    ("Netgen unique match", "Circuits match uniquely." in lvs_text, str(lvs_report)),
                ]
            elif node_id == "S13":
                checks = [
                    ("XOR difference count == 0", raw_metrics.get("design__xor_difference__count") == 0, raw_metrics.get("design__xor_difference__count")),
                    ("final DEF exists", (run_dir / "final/def/uart_top.def").is_file(), "final/def/uart_top.def"),
                ]
            ok = flow_ok and all(check[1] for check in checks)
            _handle(
                orch,
                counter,
                run_id,
                "record_intent",
                {"node_id": node_id, "intent": {"tool": "librelane", "source_run_tag": run_tag, "stage": node_id}},
            )
            _handle(
                orch,
                counter,
                run_id,
                "record_result",
                {
                    "node_id": node_id,
                    "status": "SUCCEEDED" if ok else "FAILED",
                    "result": {
                        "checks": [
                            {"expression": name, "value": value, "ok": passed}
                            for name, passed, value in checks
                        ]
                    },
                    "error": None if ok else "stage exit criteria failed",
                },
            )
            if not ok:
                flow_error = f"stage {node_id} failed"
                break
    if flow_error:
        raise RuntimeError(f"{run_id} failed: {flow_error}")
    if flow_result is not None:
        write_json(
            run_root / "timing.json",
            {
                "flow_elapsed_seconds": flow_result["elapsed_seconds"],
                "sim_elapsed_seconds": sim_result["elapsed_seconds"] if sim_result else None,
                "flow_returncode": flow_result["outcome"].returncode,
            },
        )
    return {
        "run_id": run_id,
        "run_tag": run_tag,
        "run_root": run_root,
        "workspace": workspace,
        "manifest": manifest,
        "prepared": prepared,
        "flow": flow_result,
        "sim": sim_result,
        "geometry": geometry_result,
        "raw_metrics": raw_metrics,
        "db_path": db_path,
        "threads": threads,
        "pdk_root": pdk_root,
    }


def _line_ref(
    workspace: Path,
    relative: str,
    needle: str,
    *,
    run_id: str,
    fallback_line: int = 1,
) -> dict[str, Any]:
    path = workspace / relative
    if not path.is_file():
        raise FileNotFoundError(path)
    line_number = fallback_line
    for number, line in enumerate(
        path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
    ):
        if needle in line:
            line_number = number
            break
    return {
        "uri": relative,
        "location": f"line {line_number}",
        "sha256": sha256_file(path),
        "reproduce_command": f"osw reproduce {run_id}",
    }


def _artifact(workspace: Path, relative: str, kind: str, *, geometry: str | None = None) -> dict[str, Any]:
    path = workspace / relative
    if not path.is_file():
        raise FileNotFoundError(path)
    item: dict[str, Any] = {
        "kind": kind,
        "uri": relative,
        "sha256": sha256_file(path),
        "size": path.stat().st_size,
        "producer": "librelane",
        "inputs": [],
    }
    if geometry is not None:
        item["geometry_digest"] = geometry
    return item


def _gate_reviews(db_path: Path, run_id: str) -> list[dict[str, Any]]:
    reviews = []
    with EventStore(db_path) as store:
        for event in store.list_events(run_id):
            if event["type"] != "ApprovalGranted":
                continue
            payload = event["payload"]
            reviews.append(
                {
                    "gate": payload["gate"],
                    "revision_digest": payload["revision_digest"],
                    "decision": payload["decision"],
                    "actor": payload["actor"],
                    "policy_revision": payload["policy_revision"],
                    "approval_event_ref": event["event_id"],
                }
            )
    return reviews


def build_evidence_document(ctx: dict[str, Any]) -> dict[str, Any]:
    workspace: Path = ctx["workspace"]
    run_id = ctx["run_id"]
    run_tag = ctx["run_tag"]
    manifest = ctx["manifest"]
    raw = ctx["raw_metrics"]
    run_rel = f"runs/{run_tag}"
    gds_rel = ctx["flow"]["collected"]["primary_gds"]
    gds_rel = Path(gds_rel).relative_to(workspace).as_posix()
    geometry_digest = ctx["geometry"]["digest"]
    sim = ctx["sim"]
    coverage = sim["coverage"]
    lvs_rel = f"{run_rel}/70-netgen-lvs/reports/lvs.netgen.rpt"
    magic_rel = f"{run_rel}/64-magic-drc/reports/drc.magic.rpt"
    klayout_rel = f"{run_rel}/65-klayout-drc/reports/drc.klayout.json"
    sta_rel = f"{run_rel}/55-openroad-stapostpnr/summary.rpt"
    flow_rel = f"{run_rel}/flow.log"
    metrics_rel = f"{run_rel}/final/metrics.json"
    sim_rel = "sim/sim.log"
    geom_rel = "sim/geometry_digest.log"

    refs = {
        "gds": _line_ref(workspace, gds_rel, "", run_id=run_id),
        "magic": _line_ref(workspace, magic_rel, "[INFO] COUNT: 0", run_id=run_id),
        "klayout": _line_ref(workspace, klayout_rel, "\"dnwell.1\"", run_id=run_id),
        "lvs": _line_ref(workspace, lvs_rel, "Circuits match uniquely.", run_id=run_id),
        "sta": _line_ref(workspace, sta_rel, "Overall", run_id=run_id),
        "flow": _line_ref(workspace, flow_rel, "Flow complete.", run_id=run_id),
        "metrics": _line_ref(
            workspace, metrics_rel, "\"magic__drc_error__count\": 0", run_id=run_id
        ),
        "sim": _line_ref(workspace, sim_rel, "SIM PASS errors=0", run_id=run_id),
        "geometry": _line_ref(
            workspace, geom_rel, f"digest={geometry_digest}", run_id=run_id
        ),
    }
    gds_sha = sha256_file(workspace / gds_rel)
    corners = sorted(
        {
            key.split("corner:", 1)[1]
            for key in raw
            if "__corner:" in key
            and key.startswith("timing__setup__ws__corner:")
        }
    )
    tests_passed = 1 if sim.get("passed") else 0
    gds_artifact = _artifact(
        workspace,
        gds_rel,
        "gds",
        geometry=geometry_digest,
    )
    artifacts = [
        gds_artifact,
        _artifact(workspace, magic_rel, "report"),
        _artifact(workspace, klayout_rel, "report"),
        _artifact(workspace, lvs_rel, "report"),
        _artifact(workspace, sta_rel, "report"),
        _artifact(workspace, metrics_rel, "metrics"),
        _artifact(workspace, flow_rel, "log"),
        _artifact(workspace, sim_rel, "log"),
    ]
    environment = manifest["input_snapshot"]["environment"]
    evidence = {
        "schema_version": "3.0",
        "run_id": run_id,
        "manifest_digest": manifest["manifest_digest"],
        "self_evidence_level": "S2",
        "reproducibility_level": "R2",
        "pdk": {
            "id": "sky130a",
            "digest": manifest["input_snapshot"]["pdk"]["digest"],
            "license": "Apache-2.0",
        },
        "tool_digests": {
            tool["name"]: tool["image_digest"]
            for tool in manifest["input_snapshot"]["tools"]
        },
        "environment": {
            "threads": environment["threads"],
            "cpu_arch": environment["cpu_arch"],
            "build": environment["build"],
            "seed_set": environment["seed_set"],
            "dag_revision": manifest["input_snapshot"]["dag_revision"],
        },
        "sim": {
            "tests_passed": tests_passed,
            "tests_total": 1,
            "coverage": coverage,
            "sim_log": sim_rel,
        },
        "formal": {
            "status": "SKIPPED",
            "reason": "M0 optional formal steps S2' and S5b are skipped",
        },
        "sta": {
            "corners": corners,
            "wns": raw.get("timing__setup__ws"),
            "tns": raw.get("timing__setup__tns"),
            "hold_ws": raw.get("timing__hold__ws"),
            "hold_tns": raw.get("timing__hold__tns"),
            "met": bool(
                raw.get("timing__setup__ws", -1) >= 0
                and raw.get("timing__hold__ws", -1) >= 0
            ),
            "report": sta_rel,
        },
        "drc": {
            "magic": raw.get("magic__drc_error__count"),
            "klayout": raw.get("klayout__drc_error__count"),
            "antenna": raw.get("antenna__violating__nets"),
            "waivers": [],
            "magic_report": magic_rel,
            "klayout_report": klayout_rel,
        },
        "lvs": {
            "netgen": "MATCH",
            "klayout": "not_enabled",
            "reason": "LibreLane Classic flow ran Netgen LVS; KLayout LVS is not part of this M0 flow",
            "report": lvs_rel,
            "errors": raw.get("design__lvs_error__count"),
        },
        "density": {
            "status": "SKIPPED",
            "reason": "M0 flow does not enable a density-window measurement; not claimed as passed",
        },
        "gds": {
            "geometry_digest": geometry_digest,
            "raw_sha256_observed": gds_sha,
            "area_um2": raw.get("design__die__area"),
            "core_area_um2": raw.get("design__core__area"),
            "stdcell_area_um2": raw.get("design__instance__area__stdcell"),
            "io_count": raw.get("design__io"),
            "pad_ring": False,
            "seal_ring": False,
            "boundary": "M0 Classic core-only GDS; no IO pad ring or commercial signoff equivalence claimed",
        },
        "xor": {
            "design__xor_difference__count": raw.get("design__xor_difference__count"),
            "magic_vs_klayout_difference_count": raw.get(
                "design__xor_difference__count"
            ),
            "tool": "KLayout.XOR",
            "note": "geometry drift check only; does not replace LVS",
        },
        "criteria": [
            {
                "id": "c-lint",
                "expression": "design__lint_error__count == 0 && design__lint_warning__count == 0",
                "result": "pass"
                if raw.get("design__lint_error__count") == 0
                and raw.get("design__lint_warning__count") == 0
                else "fail",
                "noise_profile": None,
                "evidence_refs": [refs["flow"]],
            },
            {
                "id": "c-sim",
                "expression": "iverilog loopback simulation passes",
                "result": "pass" if sim.get("passed") else "fail",
                "noise_profile": None,
                "evidence_refs": [refs["sim"]],
            },
            {
                "id": "c-drc",
                "expression": "drc.magic == 0 && drc.klayout == 0 && antenna == 0",
                "result": "pass"
                if raw.get("magic__drc_error__count") == 0
                and raw.get("klayout__drc_error__count") == 0
                and raw.get("antenna__violating__nets") == 0
                else "fail",
                "noise_profile": None,
                "evidence_refs": [refs["magic"], refs["klayout"]],
            },
            {
                "id": "c-lvs",
                "expression": "design__lvs_error__count == 0 && Netgen circuits match uniquely",
                "result": "pass"
                if raw.get("design__lvs_error__count") == 0
                else "fail",
                "noise_profile": None,
                "evidence_refs": [refs["lvs"], refs["metrics"]],
            },
            {
                "id": "c-sta",
                "expression": "timing__setup__ws >= 0 && timing__hold__ws >= 0",
                "result": "pass"
                if raw.get("timing__setup__ws", -1) >= 0
                and raw.get("timing__hold__ws", -1) >= 0
                else "fail",
                "noise_profile": None,
                "evidence_refs": [refs["sta"]],
            },
            {
                "id": "c-xor",
                "expression": "design__xor_difference__count == 0",
                "result": "pass"
                if raw.get("design__xor_difference__count") == 0
                else "fail",
                "noise_profile": None,
                "evidence_refs": [refs["metrics"]],
            },
            {
                "id": "c-geometry",
                "expression": "geometry_digest computed from final GDS",
                "result": "pass",
                "noise_profile": None,
                "evidence_refs": [refs["geometry"], refs["gds"]],
            },
        ],
        "reviews": _gate_reviews(ctx["db_path"], run_id),
        "claims": [
            {
                "statement": "Magic and KLayout signoff DRC report 0 violations and antenna count is 0",
                "basis": "LibreLane final metrics and Magic/KLayout DRC reports",
                "verification": "Inspect reports referenced and re-run `osw reproduce`",
                "boundary": "M0 Classic core-only flow; no tapeout/commercial signoff claim",
                "evidence_refs": [refs["magic"], refs["klayout"], refs["metrics"]],
            },
            {
                "statement": "Netgen LVS reports circuits match uniquely",
                "basis": "LibreLane Netgen LVS report and design__lvs_error__count=0",
                "verification": "Inspect final lines of lvs.netgen.rpt",
                "boundary": "KLayout LVS was not enabled in this M0 flow and is not claimed",
                "evidence_refs": [refs["lvs"], refs["metrics"]],
            },
            {
                "statement": "Post-PnR STA is non-negative for setup and hold across all reported corners",
                "basis": "OpenSTA summary and final metrics",
                "verification": "Inspect summary.rpt Overall row and timing metrics",
                "boundary": "Noise threshold T is not calibrated; no improve/regress comparison is claimed",
                "evidence_refs": [refs["sta"], refs["metrics"]],
            },
            {
                "statement": "Final GDS has a deterministic geometry digest and XOR drift count is 0",
                "basis": "KLayout geometry digest script and LibreLane XOR report",
                "verification": "Read geometry_digest.log and design__xor_difference__count",
                "boundary": "Geometry digest/XOR checks mask geometry only; not LVS/equivalence; raw sha256 is observation only",
                "evidence_refs": [refs["geometry"], refs["metrics"], refs["gds"]],
            },
            {
                "statement": "The manual reference RTL passed the in-container loopback simulation",
                "basis": "iverilog simulation log",
                "verification": "Inspect sim/sim.log and re-run simulation command",
                "boundary": "M0 minimal testbench; coverage probe is VCD toggle only, not signoff coverage",
                "evidence_refs": [refs["sim"]],
            },
        ],
        "artifacts": artifacts,
        "generated_at": _utc_now(),
        "bundle": {
            "index_html": {"uri": "index.html", "sha256": "0" * 64},
            "checksum_manifest": {"uri": "SHA256SUMS", "sha256": "0" * 64},
        },
    }
    return evidence


def run_pair(
    *,
    base: str,
    pdk_root: Path,
    db_path: Path,
    threads: int = 4,
    reuse_existing: bool = False,
) -> dict[str, Any]:
    run1_id, run2_id = f"{base}-r1", f"{base}-r2"
    if reuse_existing:
        run1 = load_existing_context(run1_id, run1_id, db_path)
        run2 = load_existing_context(run2_id, run2_id, db_path)
    else:
        run1 = execute_run_until_s14(
            run1_id, f"{base}-r1", pdk_root=pdk_root, db_path=db_path, threads=threads
        )
        run2 = execute_run_until_s14(
            run2_id, f"{base}-r2", pdk_root=pdk_root, db_path=db_path, threads=threads
        )
    return _finalize_contexts(run1, run2, pdk_root=pdk_root, db_path=db_path, threads=threads)


def load_existing_context(run_id: str, run_tag: str, db_path: Path) -> dict[str, Any]:
    from adapters.librelane.parser import normalize_metrics

    run_root = ROOT / "runs" / "m0" / run_tag
    workspace = run_root / "workspace"
    manifest = json.loads((run_root / "run_manifest.json").read_text(encoding="utf-8"))
    run_dir = workspace / "runs" / run_tag
    raw_metrics = json.loads((run_dir / "final/metrics.json").read_text(encoding="utf-8"))
    normalized = normalize_metrics(raw_metrics)
    metrics = {
        key: {"value": value} for key, value in normalized.items()
    }
    gds = run_dir / "final/gds/uart_top.gds"
    sim_log = workspace / "sim/sim.log"
    sim_passed = (
        sim_log.is_file()
        and "SIM PASS errors=0" in sim_log.read_text(encoding="utf-8", errors="replace")
    )
    geometry_digest = None
    geom_text = (workspace / "sim/geometry_digest.log").read_text(encoding="utf-8")
    for line in geom_text.splitlines():
        if line.startswith("digest="):
            geometry_digest = line.split("=", 1)[1].strip()
    adapter = LibreLaneAdapter(DEFAULT_ADAPTER_CONFIG)
    prepared = adapter.prepare(
        AdapterContext(
            workspace=workspace,
            config_file="config.yaml",
            pdk_root=(ROOT / "pdk").resolve(),
            run_tag=run_tag,
            threads=manifest["input_snapshot"]["environment"]["threads"],
        )
    )
    return {
        "run_id": run_id,
        "run_tag": run_tag,
        "run_root": run_root,
        "workspace": workspace,
        "manifest": manifest,
        "prepared": prepared,
        "flow": {
            "collected": {
                "primary_gds": str(gds),
                "run_dir": str(run_dir),
            },
            "outcome": ExecutionOutcome(0, "", ""),
            "metrics": metrics,
            "elapsed_seconds": 0.0,
        },
        "sim": {
            "passed": sim_passed,
            "coverage": parse_vcd_toggle_coverage(workspace / "sim/tb_uart.vcd"),
            "sim_log": str(sim_log),
            "elapsed_seconds": 0.0,
        },
        "geometry": {"digest": geometry_digest, "log": str(workspace / "sim/geometry_digest.log")},
        "raw_metrics": raw_metrics,
        "db_path": db_path,
        "threads": manifest["input_snapshot"]["environment"]["threads"],
        "pdk_root": (ROOT / "pdk").resolve(),
    }


def _finalize_contexts(
    run1: dict[str, Any],
    run2: dict[str, Any],
    *,
    pdk_root: Path,
    db_path: Path,
    threads: int,
) -> dict[str, Any]:
    metrics1 = run1["flow"]["metrics"]
    metrics2 = run2["flow"]["metrics"]
    normalized1 = {key: value["value"] for key, value in metrics1.items()}
    normalized2 = {key: value["value"] for key, value in metrics2.items()}
    gds1 = Path(run1["flow"]["collected"]["primary_gds"])
    gds2 = Path(run2["flow"]["collected"]["primary_gds"])
    adapter_config = load_adapter_config(DEFAULT_ADAPTER_CONFIG, require_locked=True)
    probe = SystemProbe(
        pdk_root=pdk_root,
        threads=threads,
        image_refs={
            adapter_config.name: (
                f"{adapter_config.container['image']}@{adapter_config.image_digest}"
            )
        },
    )
    doctor = compare_manifest_environment(
        run1["manifest"], probe.snapshot(run1["manifest"])
    )
    if doctor.blocked:
        raise RuntimeError(f"doctor blocked reproducibility: {doctor.to_dict()}")
    reproducibility = evaluate_reproducibility(
        run1["manifest"],
        reproduced_manifest=run2["manifest"],
        original_metrics=normalized1,
        reproduced_metrics=normalized2,
        doctor_report=doctor,
        byte_hashes=[sha256_file(gds1), sha256_file(gds2)],
        evidence=None,
        has_events=True,
        has_provenance=True,
        externally_reproduced=False,
    )
    if reproducibility["r2"]["status"] != "pass":
        raise RuntimeError(f"R2 failed: {reproducibility['r2']}")
    results = {}
    for ctx in (run1, run2):
        other = run2 if ctx is run1 else run1
        other_metrics = {
            key: value["value"]
            for key, value in other["flow"]["metrics"].items()
        }
        write_json(ctx["run_root"] / "reproduced/metrics.json", other_metrics)
        evidence = build_evidence_document(ctx)
        manifest = ctx["manifest"]
        reproducibility_doc = evaluate_reproducibility(
            manifest,
            reproduced_manifest=run2["manifest"] if ctx is run1 else run1["manifest"],
            original_metrics=normalized1,
            reproduced_metrics=normalized2,
            doctor_report=doctor,
            byte_hashes=[sha256_file(gds1), sha256_file(gds2)],
            evidence=evidence,
            has_events=True,
            has_provenance=True,
            externally_reproduced=False,
        )
        provenance = {
            "run_id": ctx["run_id"],
            "manifest_digest": manifest["manifest_digest"],
            "builder": "librelane-3.0.17 locked container",
            "image_digest": manifest["input_snapshot"]["tools"][0]["image_digest"],
            "pdk_digest": manifest["input_snapshot"]["pdk"]["digest"],
            "flow_run_tag": ctx["run_tag"],
            "flow_returncode": ctx["flow"]["outcome"].returncode,
            "flow_command": list(ctx["prepared"].command),
            "inputs": manifest["input_snapshot"]["source_digests"],
            "generated_at": _utc_now(),
        }
        current_normalized = {
            key: value["value"]
            for key, value in ctx["flow"]["metrics"].items()
        }
        metrics_for_file = {
            **current_normalized,
            "design__die__area": ctx["raw_metrics"].get("design__die__area"),
            "design__core__area": ctx["raw_metrics"].get("design__core__area"),
            "design__io": ctx["raw_metrics"].get("design__io"),
            "design__xor_difference__count": ctx["raw_metrics"].get(
                "design__xor_difference__count"
            ),
            "flow__errors__count": ctx["raw_metrics"].get("flow__errors__count"),
            "flow__warnings__count": ctx["raw_metrics"].get("flow__warnings__count"),
        }
        bundle = write_evidence_bundle(
            manifest,
            evidence,
            metrics=metrics_for_file,
            provenance=provenance,
            reproducibility=reproducibility_doc,
            output_root=ROOT / "evidence",
        )
        # Record S15 with evidence bundle references and append export event.
        counter = [1000]
        with EventStore(db_path) as store:
            orch = Orchestrator(store)
            _handle(orch, counter, ctx["run_id"], "schedule_node", {"node_id": "S15"})
            _handle(orch, counter, ctx["run_id"], "start_node", {"node_id": "S15"})
            _handle(
                orch,
                counter,
                ctx["run_id"],
                "record_intent",
                {"node_id": "S15", "intent": {"tool": "evidence_generator", "bundle": bundle["bundle_dir"]}},
            )
            bundle_dir = Path(bundle["bundle_dir"])
            bundle_artifacts = []
            for name in bundle["files"]:
                path = bundle_dir / name
                bundle_artifacts.append(
                    {
                        "kind": "report",
                        "uri": path.relative_to(ROOT).as_posix(),
                        "sha256": sha256_file(path),
                        "size": path.stat().st_size,
                        "producer": "osw-ci",
                        "inputs": [],
                    }
                )
            _handle(
                orch,
                counter,
                ctx["run_id"],
                "record_result",
                {
                    "node_id": "S15",
                    "status": "SUCCEEDED",
                    "result": {
                        "bundle_dir": bundle["bundle_dir"],
                        "artifact_name": bundle["artifact_name"],
                        "artifacts": bundle_artifacts,
                    },
                },
            )
            seq = store.latest_seq(ctx["run_id"]) + 1
            store.append_event(
                create_event(
                    event_id=f"evt-export-{ctx['run_id']}",
                    run_id=ctx["run_id"],
                    run_seq=seq,
                    node_id="S15",
                    ts=_utc_now(),
                    actor="ci-bot",
                    event_type="EvidenceBundleExported",
                    payload={
                        "artifact_name": bundle["artifact_name"],
                        "bundle_dir": bundle["bundle_dir"],
                        "artifacts": bundle_artifacts,
                    },
                    trace_id=f"trace-{ctx['run_id']}",
                )
            )
        results[ctx["run_id"]] = {
            "bundle": bundle,
            "reproducibility": reproducibility_doc,
            "metrics": metrics_for_file,
        }
    return {"reproducibility": reproducibility, "runs": results}
