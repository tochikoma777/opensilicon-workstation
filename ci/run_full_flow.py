"""Real stage-8 full-flow runner for demo/uart_apb.

Flow: requirement/spec -> real S0 spec_review + S1 rtl_gen agents (OpenAI-compatible
API, credentials only from environment) -> RTL/TB simulation -> RTL coverage ->
LibreLane Classic synthesis/P&R/STA/DRC/LVS/GDS -> geometry digest/evidence.

No fixture/unit-test provider and no fabricated EDA results are accepted.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shlex
import sys
import time
from typing import Any, Sequence
import uuid

import yaml

from adapters.base import AdapterContext
from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG, LibreLaneAdapter
from agents import OpenAICompatibleProvider, run_agent
from agents.pipeline import prepare_user_inputs, run_s0_pipeline
from ci.m0_flow import sha256_file
from ci.m0_pipeline import compute_geometry_digest, run_simulation
from ci.run_rtl_coverage import run_rtl_coverage
from orchestrator.event_store import EventStore

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "evidence/stage8/fullflow/evidence.json"
REQUIREMENT_TEXT = (
    "uart_apb：APB 接口 UART，8N1，115200 波特率，50MHz 时钟，TX/RX FIFO 深度 8。"
)
EXPECTED_RTL_FILES = ("fifo.v", "uart_tx.v", "uart_rx.v", "uart_top.v")


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _command_line() -> str:
    argv = list(getattr(sys, "orig_argv", []))
    if argv:
        return shlex.join(argv)
    return shlex.join(["python", *sys.argv])


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _invocation_summary(result: dict[str, Any]) -> dict[str, Any]:
    invocation = result.get("invocation") or {}
    return {
        "status": result.get("status"),
        "degraded": result.get("degraded"),
        "reason": result.get("reason"),
        "invocation_id": invocation.get("invocation_id"),
        "provider": invocation.get("provider"),
        "model": invocation.get("model"),
        "temperature": invocation.get("temperature"),
        "seed": invocation.get("seed"),
        "status_invocation": invocation.get("status"),
        "prompt_tokens": invocation.get("prompt_tokens"),
        "completion_tokens": invocation.get("completion_tokens"),
        "cost_est": invocation.get("cost_est"),
        "context_digest": invocation.get("context_digest"),
        "output_digest": invocation.get("output_digest"),
        "validation": invocation.get("validation"),
    }


def _prepare_workspace(run_root: Path, *, threads: int) -> Path:
    workspace = run_root / "workspace"
    if workspace.exists():
        raise FileExistsError(f"workspace exists: {workspace}")
    (workspace / "rtl").mkdir(parents=True)
    (workspace / "tb").mkdir(parents=True)
    demo = ROOT / "demo/uart_apb"
    config = yaml.safe_load((demo / "config.yaml").read_text(encoding="utf-8"))
    config["ROUTING_CORES"] = threads
    (workspace / "config.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False), encoding="utf-8"
    )
    tb = demo / "tb/tb_uart.v"
    (workspace / "tb/tb_uart.v").write_text(tb.read_text(encoding="utf-8"), encoding="utf-8")
    return workspace


def _write_generated_rtl(workspace: Path, files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    written: list[dict[str, Any]] = []
    rtl_root = (workspace / "rtl").resolve()
    for item in files:
        path_text = str(item.get("path") or "")
        content = str(item.get("content") or "")
        if not path_text or not content:
            raise ValueError("RTLGen output has an empty path/content entry")
        name = Path(path_text).name
        if name not in EXPECTED_RTL_FILES:
            raise ValueError(f"RTLGen output unexpected file: {path_text}")
        target = (rtl_root / name).resolve()
        if target.parent != rtl_root:
            raise ValueError(f"RTLGen output escapes rtl/: {path_text}")
        target.write_text(content, encoding="utf-8")
        written.append(
            {
                "path": f"rtl/{name}",
                "bytes": target.stat().st_size,
                "sha256": sha256_file(target),
            }
        )
    present = {item["path"] for item in written}
    missing = [f"rtl/{name}" for name in EXPECTED_RTL_FILES if f"rtl/{name}" not in present]
    if missing:
        raise ValueError(f"RTLGen output missing expected RTL files: {missing}")
    return written


def _run_eda_flow(
    workspace: Path, pdk_root: Path, run_tag: str, threads: int
) -> dict[str, Any]:
    adapter = LibreLaneAdapter(DEFAULT_ADAPTER_CONFIG)
    context = AdapterContext(
        workspace=workspace.resolve(),
        config_file="config.yaml",
        pdk_root=pdk_root.resolve(),
        run_tag=run_tag,
        threads=threads,
    )
    prepared = adapter.prepare(context)
    started = time.time()
    outcome = adapter.run()
    elapsed = time.time() - started
    collected = adapter.collect()
    adapter_metrics = adapter.metrics()
    raw_metrics = collected.get("raw_metrics") or {}
    run_dir = Path(collected["run_dir"]) if collected.get("run_dir") else None
    gds_path = Path(collected["primary_gds"]) if collected.get("primary_gds") else None
    lvs_report = run_dir / "70-netgen-lvs/reports/lvs.netgen.rpt" if run_dir else None
    lvs_text = (
        lvs_report.read_text(encoding="utf-8", errors="replace")
        if lvs_report and lvs_report.is_file()
        else ""
    )
    checks = {
        "flow_returncode_zero": outcome.returncode == 0,
        "primary_gds_present": bool(gds_path and gds_path.is_file()),
        "synthesis_error_zero": raw_metrics.get("synthesis__check_error__count") == 0,
        "unmapped_cells_zero": raw_metrics.get("design__instance_unmapped__count") == 0,
        "route_drc_zero": raw_metrics.get("route__drc_errors") == 0,
        "magic_drc_zero": raw_metrics.get("magic__drc_error__count") == 0,
        "klayout_drc_zero": raw_metrics.get("klayout__drc_error__count") == 0,
        "netgen_lvs_match": "Circuits match uniquely." in lvs_text,
        "lvs_error_zero": raw_metrics.get("design__lvs_error__count") == 0,
        "sta_setup_nonnegative": float(raw_metrics.get("timing__setup__ws", -1)) >= 0,
        "sta_hold_nonnegative": float(raw_metrics.get("timing__hold__ws", -1)) >= 0,
        "xor_zero": raw_metrics.get("design__xor_difference__count") == 0,
    }
    geometry = None
    if gds_path and gds_path.is_file() and workspace.is_dir():
        geometry = compute_geometry_digest(
            workspace, pdk_root, gds_path.relative_to(workspace).as_posix()
        )
        raw_metrics_path = run_dir / "final/metrics.json" if run_dir else None
        if raw_metrics_path and raw_metrics_path.is_file():
            raw_metrics = json.loads(raw_metrics_path.read_text(encoding="utf-8"))
    if run_dir is None:
        pass
    return {
        "adapter": "LibreLaneAdapter",
        "command": list(prepared.command),
        "returncode": outcome.returncode,
        "elapsed_seconds": round(elapsed, 2),
        "stdout_log": (workspace / f"adapter-{run_tag}.stdout.log").as_posix(),
        "stderr_log": (workspace / f"adapter-{run_tag}.stderr.log").as_posix(),
        "run_dir": run_dir.as_posix() if run_dir else None,
        "gds_path": gds_path.as_posix() if gds_path else None,
        "gds_sha256": sha256_file(gds_path) if gds_path and gds_path.is_file() else None,
        "lvs_report": lvs_report.as_posix() if lvs_report else None,
        "geometry_digest": geometry,
        "metrics": {key: value.get("value") if isinstance(value, dict) else value for key, value in adapter_metrics.items()},
        "raw_metrics_subset": {
            key: raw_metrics.get(key)
            for key in (
                "design__die__area",
                "design__core__area",
                "design__instance__area",
                "design__instance__count",
                "synthesis__check_error__count",
                "design__inferred_latch__count",
                "design__instance_unmapped__count",
                "route__drc_errors",
                "magic__drc_error__count",
                "klayout__drc_error__count",
                "design__lvs_error__count",
                "timing__setup__ws",
                "timing__hold__ws",
                "timing__setup_vio__count",
                "timing__hold_vio__count",
                "design__xor_difference__count",
                "antenna__violating__nets",
            )
        },
        "checks": checks,
        "status": "pass" if all(checks.values()) else "fail",
    }


def run_full_flow(
    *,
    run_id: str | None = None,
    threads: int = 4,
    timeout_seconds: float = 240.0,
    output: Path | str = DEFAULT_OUTPUT,
    pdk_root: Path | str | None = None,
) -> dict[str, Any]:
    run_id = run_id or f"fullflow-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    run_root = ROOT / "runs/stage8-fullflow" / run_id
    if run_root.exists():
        raise FileExistsError(f"run root exists: {run_root}")
    run_root.mkdir(parents=True)
    output_dir = Path(output).parent
    output_dir.mkdir(parents=True, exist_ok=True)
    pdk_root_path = Path(pdk_root) if pdk_root is not None else ROOT / "pdk"
    pdk_root_path = pdk_root_path.resolve()
    spec_text = (ROOT / "demo/uart_apb/spec.md").read_text(encoding="utf-8")
    reference_rtl_text = "\n\n".join(
        f"// {path.name}\n{path.read_text(encoding='utf-8')}"
        for path in sorted((ROOT / "demo/uart_apb/rtl").glob("*.v"))
    )
    workspace = _prepare_workspace(run_root, threads=threads)
    db_path = run_root / "events.sqlite3"
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "kind": "full_flow_real",
        "run_id": run_id,
        "generated_at": _utc_now(),
        "started_at": _utc_now(),
        "reproduce_command": _command_line(),
        "python": platform.python_version(),
        "design": "uart_apb",
        "workspace": workspace.as_posix(),
        "event_db": db_path.as_posix(),
        "inputs": {
            "requirement_text": REQUIREMENT_TEXT,
            "spec_sha256": sha256_file(ROOT / "demo/uart_apb/spec.md"),
            "reference_rtl_supplied_to_s1": True,
            "reference_rtl_sha256": sha256_file(ROOT / "demo/uart_apb/rtl/uart_top.v"),
        },
        "status": "fail",
        "stages": {},
    }
    started = time.time()
    provider_name = "openai_compatible"
    model = os.environ.get("OSW_LLM_MODEL") or "deepseek-flash"
    base_url = os.environ.get("OSW_LLM_BASE_URL") or ""
    if not os.environ.get("OSW_LLM_API_KEY") or not base_url:
        report["reason"] = (
            "未获得 + 原因：缺少 OSW_LLM_API_KEY / OSW_LLM_BASE_URL 环境变量；"
            "请由负责人通过 `set -a; source .env; set +a` 注入，不读取或打印密钥"
        )
        _write_json(Path(output), report)
        return report
    provider = OpenAICompatibleProvider(
        model=model,
        base_url=base_url,
        api_key_env="OSW_LLM_API_KEY",
        timeout_seconds=timeout_seconds,
    )
    probe = provider.probe()
    report["provider"] = {
        "name": provider_name,
        "model": model,
        "base_url": base_url,
        "api_key_present": bool(probe.get("api_key_present")),
        "probe": {k: v for k, v in probe.items() if k != "models"},
    }
    if not probe.get("available") or probe.get("model_present") is False:
        report["reason"] = f"未获得 + 原因：真实 API endpoint 不可用：{probe.get('reason') or 'model missing'}"
        _write_json(Path(output), report)
        return report

    # S0 + S1 real agents
    s0_stage: dict[str, Any]
    s1_stage: dict[str, Any]
    with EventStore(db_path) as store:
        s0_t = time.time()
        s0 = run_s0_pipeline(
            store=store,
            run_id=run_id,
            provider=provider,
            workspace=workspace,
            requirement_text=REQUIREMENT_TEXT,
            spec_text=spec_text,
            has_rtl=True,
            run_options={
                "model": model,
                "timeout_seconds": timeout_seconds,
            },
        )
        s0_elapsed = round(time.time() - s0_t, 2)
        s0_result = s0.get("agent_result") or {}
        s0_stage = {
            "agent": "spec_review",
            "elapsed_seconds": s0_elapsed,
            "output_path": s0.get("output_path"),
            "summary": _invocation_summary(s0_result),
            "status": "succeeded" if s0_result.get("status") == "succeeded" and s0_result.get("degraded") is False else "failed",
        }
        if s0.get("output_path"):
            _write_json(Path(output_dir / "spec_review.json"), s0_result.get("output"))
        report["stages"]["S0"] = s0_stage
        if s0_stage["status"] != "succeeded":
            report["reason"] = f"S0 spec_review 未成功：{s0_result.get('reason')}"
            _write_json(Path(output), report)
            return report

        s1_t = time.time()
        s1_result = run_agent(
            "rtl_gen",
            store=store,
            run_id=run_id,
            stage="S1",
            provider=provider,
            inputs={
                "requirements": REQUIREMENT_TEXT,
                "spec": spec_text,
                "rtl": reference_rtl_text,
            },
            run_options={"model": model, "timeout_seconds": timeout_seconds},
            workspace=workspace,
        )
        s1_elapsed = round(time.time() - s1_t, 2)
        s1_stage = {
            "agent": "rtl_gen",
            "elapsed_seconds": s1_elapsed,
            "summary": _invocation_summary(s1_result),
            "status": "succeeded" if s1_result.get("status") == "succeeded" and s1_result.get("degraded") is False else "failed",
        }
        report["stages"]["S1"] = s1_stage
        if s1_stage["status"] != "succeeded" or not isinstance(s1_result.get("output"), dict):
            report["reason"] = f"S1 rtl_gen 未成功：{s1_result.get('reason')}"
            _write_json(Path(output), report)
            return report
        rtl_output = s1_result["output"]
        _write_json(Path(output_dir / "rtl_gen.json"), rtl_output)
        try:
            rtl_files = _write_generated_rtl(workspace, list(rtl_output.get("files") or []))
        except Exception as exc:  # noqa: BLE001 - record honest failure in evidence
            report["reason"] = f"RTLGen 输出不可用：{exc}"
            _write_json(Path(output), report)
            return report
        report["rtl_files"] = rtl_files

    # Simulation
    sim_t = time.time()
    sim = run_simulation(workspace, pdk_root_path, f"sim-{run_id}")
    sim_elapsed = round(time.time() - sim_t, 2)
    report["simulation"] = {
        "status": "pass" if sim.get("passed") else "fail",
        "passed": bool(sim.get("passed")),
        "elapsed_seconds": sim_elapsed,
        "sim_log": sim.get("sim_log"),
        "returncode": sim.get("returncode"),
        "runner_stdout_tail": (sim.get("stdout") or "")[-1000:],
        "runner_stderr_tail": (sim.get("stderr") or "")[-1000:],
    }
    if not sim.get("passed"):
        report["reason"] = "RTL/TB 仿真未通过（未找到 SIM PASS errors=0）"
        _write_json(Path(output), report)
        return report

    # RTL coverage on generated RTL
    coverage_t = time.time()
    coverage_output = output_dir / "rtl-coverage.json"
    coverage = run_rtl_coverage(
        design="uart_apb",
        workspace=run_root / "rtl-coverage/workspace",
        output=coverage_output,
        threshold=90.0,
        rtl_dir=workspace / "rtl",
        testbench=workspace / "tb/tb_uart.v",
    )
    report["rtl_coverage"] = {
        "status": coverage.get("status"),
        "simulation_passed": coverage.get("simulation_passed"),
        "meets_threshold": coverage.get("meets_threshold"),
        "threshold_percent": coverage.get("threshold_percent"),
        "coverage": coverage.get("coverage"),
        "fsm_coverage": coverage.get("fsm_coverage"),
        "reasons": coverage.get("reasons"),
        "output": coverage_output.as_posix(),
        "elapsed_seconds": round(time.time() - coverage_t, 2),
    }

    # EDA full flow
    eda = _run_eda_flow(workspace, pdk_root_path, f"flow-{run_id}", threads)
    report["eda"] = eda
    all_stages_ok = (
        report["stages"]["S0"]["status"] == "succeeded"
        and report["stages"]["S1"]["status"] == "succeeded"
        and report["simulation"]["status"] == "pass"
        and report["rtl_coverage"]["status"] == "pass"
        and eda["status"] == "pass"
    )
    report["status"] = "pass" if all_stages_ok else "fail"
    report["elapsed_seconds"] = round(time.time() - started, 2)
    report["finished_at"] = _utc_now()
    if not all_stages_ok:
        report["reason"] = "存在未通过阶段，详见各阶段状态与日志（未聚合为全绿）"
    report["boundary"] = (
        "真实 S0/S1 Agent 通过负责人提供的 OpenAI-compatible API（当前 deepseek-flash；"
        "数据发往该端点、非本地零外联）生成 RTL；RTL/TB 仿真、RTL 覆盖率与 LibreLane "
        "Classic 综合/P&R/STA/DRC/LVS/GDS 均为真实运行证据。pad ring 与第二 LVS 证据见 "
        "evidence/stage8/sky130-fullchip.json 与 evidence/stage8/second-lvs.json。"
    )
    _write_json(Path(output), report)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_full_flow")
    parser.add_argument("--run-id")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=240.0)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--pdk-root")
    args = parser.parse_args(argv)
    report = run_full_flow(
        run_id=args.run_id,
        threads=args.threads,
        timeout_seconds=args.timeout,
        output=Path(args.output),
        pdk_root=Path(args.pdk_root) if args.pdk_root else None,
    )
    summary = {
        "run_id": report.get("run_id"),
        "status": report.get("status"),
        "reason": report.get("reason"),
        "simulation": (report.get("simulation") or {}).get("status"),
        "rtl_coverage": (report.get("rtl_coverage") or {}).get("status"),
        "eda": (report.get("eda") or {}).get("status"),
        "output": args.output,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
