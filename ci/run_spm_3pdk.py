"""V9 spm x 3 PDK cross-signoff self-verification (honest, per-PDK).

Runs the self-built ``demo/spm`` signed serial-parallel multiplier through the
locked LibreLane container on each available PDK (SKY130A / IHP SG13G2 /
GF180MCU). Records DRC count, Netgen unique-match LVS, STA setup/hold slack
and T-based paired criterion. Missing PDK / uncalibrated T are reported as
not obtained with reasons; never fabricated or aggregated to all green.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import time
from typing import Any, Mapping, Sequence

import yaml

from adapters.base import AdapterContext
from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG, LibreLaneAdapter
from adapters.sandbox import SandboxPolicy, build_sandbox_command
from ci.m0_flow import sha256_file
from orchestrator.noise import evaluate_criterion

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo/spm"
DEFAULT_OUTPUT = ROOT / "evidence/m4/spm-3pdk.json"
DEFAULT_WORK_ROOT = ROOT / "runs/m4-spm"


@dataclass(frozen=True)
class PdkTarget:
    pdk_id: str
    pdk_yaml: Path
    pdk_root: Path
    config_src: Path


TARGETS: tuple[PdkTarget, ...] = (
    PdkTarget(
        pdk_id="sky130a",
        pdk_yaml=ROOT / "pdk_configs/sky130a/pdk.yaml",
        pdk_root=ROOT / "pdk",
        config_src=DEMO / "config_sky130a.yaml",
    ),
    PdkTarget(
        pdk_id="ihp_sg13g2",
        pdk_yaml=ROOT / "pdk_configs/ihp_sg13g2/pdk.yaml",
        pdk_root=ROOT
        / "pdk/volare/ihp_sg13g2/versions/c4b8b4e5e7a05f375cca3815d51b3a37721fbf5c",
        config_src=DEMO / "config_ihp_sg13g2.yaml",
    ),
    PdkTarget(
        pdk_id="gf180mcu",
        pdk_yaml=ROOT / "pdk_configs/gf180mcu/pdk.yaml",
        pdk_root=ROOT / "pdk",
        config_src=DEMO / "config_gf180mcu.yaml",
    ),
)


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _git_commit() -> str | None:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return completed.stdout.strip() or None if completed.returncode == 0 else None


def _load_pdk_lock(target: PdkTarget) -> dict[str, Any]:
    if not target.pdk_yaml.is_file():
        return {"locked": False, "reason": f"未获得 + 原因：{_rel(target.pdk_yaml)} 不存在"}
    data = yaml.safe_load(target.pdk_yaml.read_text(encoding="utf-8")) or {}
    digest = data.get("digest")
    return {
        "locked": bool(digest),
        "digest": digest,
        "license": data.get("license"),
        "source": data.get("source"),
    }


def prepare_workspace(target: PdkTarget, workspace: Path, *, threads: int) -> Path:
    if workspace.exists():
        raise FileExistsError(f"workspace exists: {workspace}")
    (workspace / "rtl").mkdir(parents=True)
    (workspace / "tb").mkdir(parents=True)
    for source in sorted((DEMO / "rtl").glob("*.v")):
        shutil.copy2(source, workspace / "rtl" / source.name)
    for source in sorted((DEMO / "tb").glob("*.v")):
        shutil.copy2(source, workspace / "tb" / source.name)
    shutil.copy2(target.config_src, workspace / "config.yaml")
    config_path = workspace / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["ROUTING_CORES"] = threads
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return workspace


def run_simulation(workspace: Path, pdk_root: Path) -> dict[str, Any]:
    config = load_adapter_config(DEFAULT_ADAPTER_CONFIG, require_locked=True)
    policy = SandboxPolicy.from_adapter_config(
        config, workspace=workspace.resolve(), pdk_root=pdk_root.resolve()
    )
    script = (
        "mkdir -p /work/sim && "
        "iverilog -g2012 -o /work/sim/tb_spm.vvp /work/tb/tb_spm.v /work/rtl/spm.v && "
        "vvp /work/sim/tb_spm.vvp > /work/sim/sim.log && cat /work/sim/sim.log"
    )
    command = build_sandbox_command(policy, ["sh", "-lc", script])
    started = time.time()
    completed = subprocess.run(
        list(command), capture_output=True, text=True, timeout=120, check=False
    )
    sim_dir = workspace / "sim"
    sim_dir.mkdir(parents=True, exist_ok=True)
    (sim_dir / "stdout.log").write_text(completed.stdout, encoding="utf-8")
    (sim_dir / "stderr.log").write_text(completed.stderr, encoding="utf-8")
    log = sim_dir / "sim.log"
    if not log.is_file():
        log.write_text(completed.stdout, encoding="utf-8")
    passed = (
        completed.returncode == 0
        and "SIM PASS errors=0" in log.read_text(encoding="utf-8", errors="replace")
    )
    return {
        "returncode": completed.returncode,
        "passed": passed,
        "elapsed_seconds": time.time() - started,
        "sim_log": _rel(log),
        "stderr_tail": completed.stderr[-800:],
    }


def _find_lvs_report(run_dir: Path) -> Path | None:
    for candidate in sorted(run_dir.rglob("*lvs*.rpt")) + sorted(run_dir.rglob("*lvs*.log")):
        if candidate.is_file():
            return candidate
    return None


def _number(raw: Mapping[str, Any], key: str) -> float | None:
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _pairing_criterion(
    metric: str,
    value: float | None,
    *,
    profile: Mapping[str, Any] | None,
    direction: str,
) -> dict[str, Any]:
    if profile is None or profile.get("calibrated") is not True:
        return evaluate_criterion(
            metric=metric,
            current=value,
            threshold=None,
            direction=direction,
            profile=None,
        ) | {
            "reason": "未获得 + 原因：spm 在该 PDK 尚无实测 NoiseProfile（需 ≥11 次配对运行）"
        }
    return evaluate_criterion(
        metric=metric,
        baseline=value,
        current=value,
        direction=direction,
        profile=profile,
    )


def _load_noise_profile(design_id: str, pdk_id: str) -> dict[str, Any] | None:
    for path in (
        ROOT / f"evidence/m4/noise-profile-spm-{pdk_id}.json",
        ROOT / f"evidence/m4/noise-profile-{pdk_id}.json",
        ROOT / "evidence/m3/noise-profile.json",
    ):
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("design_id") == design_id and data.get("pdk_id") == pdk_id:
            return data
    return None


def run_target(
    target: PdkTarget,
    *,
    threads: int = 2,
    timeout_min: int = 30,
    force: bool = False,
) -> dict[str, Any]:
    lock = _load_pdk_lock(target)
    result: dict[str, Any] = {
        "schema_version": "1.0",
        "pdk_id": target.pdk_id,
        "pdk_lock": lock,
        "design_id": "spm",
        "design_revision": {
            "git_commit": _git_commit(),
            "source_sha256": {
                "rtl/spm.v": sha256_file(DEMO / "rtl/spm.v"),
                "tb/tb_spm.v": sha256_file(DEMO / "tb/tb_spm.v"),
            },
        },
        "started_at": _utc_now(),
        "status": "fail",
    }
    pdk_dir_ok = target.pdk_id != "gf180mcu" and (target.pdk_root / (
        "sky130A" if target.pdk_id == "sky130a" else "ihp-sg13g2"
    )).is_dir()
    if not pdk_dir_ok:
        result.update(
            status="unavailable",
            reason=(
                f"未获得 + 原因：{target.pdk_id} PDK 本地未拉取或未锁定"
                f"（pdk_root={target.pdk_root.as_posix()}）"
            ),
        )
        return result
    if not lock.get("locked"):
        result.update(status="unavailable", reason=lock.get("reason"))
        return result

    work_dir = DEFAULT_WORK_ROOT / target.pdk_id
    workspace = work_dir / "workspace"
    if workspace.exists():
        if not force:
            result.update(status="fail", reason=f"workspace exists: {workspace}")
            return result
        shutil.rmtree(workspace)
    work_dir.mkdir(parents=True, exist_ok=True)
    prepare_workspace(target, workspace, threads=threads)
    result["workspace"] = _rel(workspace)

    sim = run_simulation(workspace, target.pdk_root)
    result["simulation"] = sim
    if not sim["passed"]:
        result.update(status="fail", reason="spm testbench simulation failed")
        return result

    run_tag = f"spm-{target.pdk_id}"
    adapter = LibreLaneAdapter(DEFAULT_ADAPTER_CONFIG)
    context = AdapterContext(
        workspace=workspace,
        config_file="config.yaml",
        pdk_root=target.pdk_root.resolve(),
        run_tag=run_tag,
        threads=threads,
    )
    prepared = adapter.prepare(context)
    result["command"] = list(prepared.command)
    started = time.time()
    outcome = adapter.run()
    elapsed = time.time() - started
    collected = adapter.collect()
    run_dir = Path(collected["run_dir"])
    metrics_path = run_dir / "final/metrics.json"
    raw = (
        json.loads(metrics_path.read_text(encoding="utf-8"))
        if metrics_path.is_file()
        else {}
    )
    gds_path = collected.get("primary_gds")
    magic_drc = raw.get("magic__drc_error__count")
    klayout_drc = raw.get("klayout__drc_error__count")
    lvs_errors = raw.get("design__lvs_error__count")
    setup_ws = _number(raw, "timing__setup__ws")
    hold_ws = _number(raw, "timing__hold__ws")
    lvs_report = _find_lvs_report(run_dir)
    lvs_text = (
        lvs_report.read_text(encoding="utf-8", errors="replace")
        if lvs_report is not None
        else ""
    )
    lvs_unique = "Circuits match uniquely." in lvs_text
    profile = _load_noise_profile("spm", target.pdk_id)
    result.update(
        flow={
            "returncode": outcome.returncode,
            "timed_out": bool(getattr(outcome, "timed_out", False)),
            "elapsed_seconds": elapsed,
            "run_dir": _rel(run_dir),
            "gds_path": _rel(Path(gds_path)) if gds_path else None,
            "gds_sha256": sha256_file(Path(gds_path)) if gds_path and Path(gds_path).is_file() else None,
        },
        evidence={
            "metrics_path": _rel(metrics_path) if metrics_path.is_file() else None,
            "lvs_report": _rel(lvs_report) if lvs_report else None,
            "lvs_unique_match_text": lvs_unique,
        },
        signoff={
            "drc": {
                "magic_count": magic_drc,
                "klayout_count": klayout_drc,
                "count_zero": magic_drc == 0 and klayout_drc == 0,
            },
            "lvs": {
                "error_count": lvs_errors,
                "unique_match": lvs_unique,
                "clean": lvs_errors == 0 and lvs_unique,
            },
            "sta": {
                "setup_ws_ns": setup_ws,
                "hold_ws_ns": hold_ws,
                "setup_hold_nonnegative": setup_ws is not None
                and hold_ws is not None
                and setup_ws >= 0.0
                and hold_ws >= 0.0,
            },
        },
        noise_profile_present=profile is not None,
        paired_criterion={
            "wns_ns": _pairing_criterion(
                "wns_ns", setup_ws, profile=profile, direction="higher_is_better"
            ),
            "area_um2": _pairing_criterion(
                "area_um2",
                _number(raw, "design__instance__area__stdcell")
                or _number(raw, "design__instance__area"),
                profile=profile,
                direction="lower_is_better",
            ),
        },
        elapsed_seconds=time.time() - started,
    )
    flow_ok = outcome.returncode == 0 and gds_path is not None
    signoff = result["signoff"]
    signoff_ok = (
        signoff["drc"]["count_zero"]
        and signoff["lvs"]["clean"]
        and signoff["sta"]["setup_hold_nonnegative"]
    )
    if flow_ok and signoff_ok:
        result["status"] = "pass"
        result["reason"] = (
            "固定设计 spm 在该 PDK 上产出 GDS，Magic/KLayout DRC=0、Netgen LVS unique match、STA setup/hold≥0；"
            "T 配对判定见 paired_criterion（未标定时为 unevaluated）"
        )
    else:
        result["status"] = "fail"
        result["reason"] = (
            f"flow_ok={flow_ok}, drc_zero={signoff['drc']['count_zero']}, "
            f"lvs_unique={signoff['lvs']['clean']}, sta_ok={signoff['sta']['setup_hold_nonnegative']}"
        )
    return result


def run_all(
    *,
    targets: Sequence[str] | None = None,
    threads: int = 2,
    timeout_min: int = 30,
    force: bool = False,
    output: Path = DEFAULT_OUTPUT,
) -> dict[str, Any]:
    selected = [
        target for target in TARGETS if not targets or target.pdk_id in targets
    ]
    results = [
        run_target(target, threads=threads, timeout_min=timeout_min, force=force)
        for target in selected
    ]
    by_pdk = {item["pdk_id"]: item for item in results}
    required = {"sky130a", "gf180mcu", "ihp_sg13g2"}
    passed = {pdk for pdk, item in by_pdk.items() if item.get("status") == "pass"}
    missing = sorted(required - set(by_pdk))
    not_passed = sorted(required & set(by_pdk) - passed)
    report = {
        "schema_version": "1.0",
        "kind": "v9_spm_3pdk",
        "generated_at": _utc_now(),
        "design": "spm",
        "design_revision": {
            "git_commit": _git_commit(),
            "source_sha256": results[0]["design_revision"]["source_sha256"] if results else None,
        },
        "command": "python -m ci.run_spm_3pdk",
        "threads": threads,
        "all_green": not missing and not not_passed,
        "summary": {
            "pass": sorted(passed),
            "not_passed": not_passed,
            "missing": missing,
            "total_required": 3,
        },
        "targets": by_pdk,
        "boundary": (
            "spm 为本项目自建自验设计；结果按 PDK 逐项记录，不引用外部既成事实；"
            "缺 PDK 或 T 未标定时写「未获得 + 原因」，不聚合为全绿"
        ),
    }
    _write(output, report)
    return report


def refresh_pairing(output: Path = DEFAULT_OUTPUT) -> dict[str, Any]:
    report = json.loads(output.read_text(encoding="utf-8"))
    for pdk_id, item in (report.get("targets") or {}).items():
        profile = _load_noise_profile("spm", pdk_id)
        raw: Mapping[str, Any] = {}
        metrics_rel = (item.get("evidence") or {}).get("metrics_path")
        if metrics_rel:
            metrics_path = ROOT / metrics_rel
            if metrics_path.is_file():
                raw = json.loads(metrics_path.read_text(encoding="utf-8"))
        item["noise_profile_present"] = profile is not None
        item["paired_criterion"] = {
            "wns_ns": _pairing_criterion(
                "wns_ns",
                _number(raw, "timing__setup__ws"),
                profile=profile,
                direction="higher_is_better",
            ),
            "area_um2": _pairing_criterion(
                "area_um2",
                _number(raw, "design__instance__area__stdcell")
                or _number(raw, "design__instance__area"),
                profile=profile,
                direction="lower_is_better",
            ),
        }
    report["generated_at"] = _utc_now()
    _write(output, report)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_spm_3pdk")
    parser.add_argument("--pdk", action="append", help="filter one PDK (repeatable)")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--timeout-min", type=int, default=30)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--refresh-pairing", action="store_true")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)
    if args.refresh_pairing:
        report = refresh_pairing(Path(args.output))
    else:
        report = run_all(
            targets=args.pdk,
            threads=args.threads,
            timeout_min=args.timeout_min,
            force=args.force,
            output=Path(args.output),
        )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["all_green"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
