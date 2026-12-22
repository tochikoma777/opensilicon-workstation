"""Second-demo noise calibration: 11 equivalent spm variants through LibreLane.

Equivalent variants change only internal signal names (reference + 10 rename
combinations), each verified functional by the spm testbench before a real
SKY130A LibreLane Classic flow run. Results feed ci.noise.calibrate_noise_profile.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import time
from typing import Any, Mapping, Sequence

import yaml

from adapters.base import AdapterContext
from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG, LibreLaneAdapter
from adapters.sandbox import SandboxPolicy, build_sandbox_command
from ci.m0_flow import sha256_file
from ci.noise import calibrate_noise_profile
from ci.run_spm_3pdk import DEMO, _rel, _write, _number

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "evidence/m4/spm-noise"
DEFAULT_PROFILE = ROOT / "evidence/m4/noise-profile-spm-sky130a.json"
DEFAULT_CALIBRATION = ROOT / "evidence/m4/spm-noise-calibration.json"

INTERNAL_NAMES = (
    "multiplicand",
    "multiplier",
    "accumulator",
    "count",
    "sign",
    "a_ext",
    "b_ext",
    "abs_a",
    "abs_b",
    "acc_value",
)


def _variant_specs() -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = [{"id": "v00", "label": "reference", "renames": {}}]
    groups = [
        ("multiplicand", "multiplier"),
        ("accumulator", "count"),
        ("sign", "a_ext"),
        ("b_ext", "abs_a"),
        ("abs_b", "acc_value"),
        ("multiplicand", "accumulator"),
        ("multiplier", "count"),
        ("a_ext", "b_ext"),
        ("abs_a", "abs_b"),
        tuple(INTERNAL_NAMES[:5]),
    ]
    for index, names in enumerate(groups, start=1):
        vid = f"v{index:02d}"
        specs.append(
            {
                "id": vid,
                "label": "rename-" + "-".join(names),
                "renames": {name: f"{name}_{vid}" for name in names},
            }
        )
    return specs


VARIANT_SPECS = _variant_specs()


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _apply_renames(workspace: Path, renames: Mapping[str, str]) -> None:
    path = workspace / "rtl/spm.v"
    text = path.read_text(encoding="utf-8")
    for old, new in renames.items():
        updated, count = re.subn(rf"\b{re.escape(old)}\b", new, text)
        if count == 0:
            raise RuntimeError(f"rename target not found: {old}")
        text = updated
    path.write_text(text, encoding="utf-8")


def _run_sim(workspace: Path, pdk_root: Path) -> bool:
    config = load_adapter_config(DEFAULT_ADAPTER_CONFIG, require_locked=True)
    policy = SandboxPolicy.from_adapter_config(
        config, workspace=workspace.resolve(), pdk_root=pdk_root.resolve()
    )
    script = (
        "mkdir -p /work/sim && "
        "iverilog -g2012 -o /work/sim/tb_spm.vvp /work/tb/tb_spm.v /work/rtl/spm.v && "
        "vvp /work/sim/tb_spm.vvp > /work/sim/sim.log && cat /work/sim/sim.log"
    )
    completed = subprocess_run(policy, ["sh", "-lc", script], 120)
    log = workspace / "sim/sim.log"
    return (
        completed.returncode == 0
        and log.is_file()
        and "SIM PASS errors=0" in log.read_text(encoding="utf-8", errors="replace")
    )


def subprocess_run(policy: SandboxPolicy, args: list[str], timeout: int):
    import subprocess

    command = build_sandbox_command(policy, args)
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


def _calibration_metrics(raw: Mapping[str, Any]) -> dict[str, float | None]:
    wns = _number(raw, "timing__setup__ws")
    power = _number(raw, "power__total")
    return {
        "effective_clock_period_ns": (20.0 - wns) if wns is not None else None,
        "wns_ns": wns,
        "hold_wns_ns": _number(raw, "timing__hold__ws"),
        "area_um2": _number(raw, "design__instance__area__stdcell")
        or _number(raw, "design__instance__area"),
        "power_proxy_mw": power * 1000.0 if power is not None else None,
        "wire_length_um": _number(raw, "route__wirelength")
        or _number(raw, "route__wirelength__estimated"),
    }


def run_variant(
    spec: Mapping[str, Any],
    *,
    output_dir: Path = DEFAULT_OUTPUT,
    threads: int = 2,
    force: bool = False,
    validate_only: bool = False,
) -> dict[str, Any]:
    vid = str(spec["id"])
    result_path = output_dir / f"{vid}.json"
    if result_path.is_file() and not force:
        existing = json.loads(result_path.read_text(encoding="utf-8"))
        if existing.get("status") in ("pass", "validated"):
            return existing
    workspace = ROOT / "runs/m4-spm-noise" / vid / "workspace"
    if workspace.exists():
        if force:
            shutil.rmtree(workspace)
        else:
            raise FileExistsError(f"workspace exists without result: {workspace}")
    (workspace / "rtl").mkdir(parents=True)
    (workspace / "tb").mkdir(parents=True)
    shutil.copy2(DEMO / "rtl/spm.v", workspace / "rtl/spm.v")
    shutil.copy2(DEMO / "tb/tb_spm.v", workspace / "tb/tb_spm.v")
    shutil.copy2(DEMO / "config_sky130a.yaml", workspace / "config.yaml")
    config = yaml.safe_load((workspace / "config.yaml").read_text(encoding="utf-8"))
    config["ROUTING_CORES"] = threads
    (workspace / "config.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    _apply_renames(workspace, spec.get("renames") or {})

    pdk_root = (ROOT / "pdk").resolve()
    result: dict[str, Any] = {
        "schema_version": "1.0",
        "variant_id": vid,
        "label": spec["label"],
        "renames": spec.get("renames") or {},
        "design_id": "spm",
        "pdk_id": "sky130a",
        "threads": threads,
        "source_sha256": sha256_file(workspace / "rtl/spm.v"),
        "workspace": _rel(workspace),
        "started_at": _utc_now(),
    }
    sim_passed = _run_sim(workspace, pdk_root)
    result["simulation_passed"] = sim_passed
    if not sim_passed:
        result.update(status="fail", error="variant simulation failed")
        _write(result_path, result)
        return result
    if validate_only:
        result["status"] = "validated"
        return result
    adapter = LibreLaneAdapter(DEFAULT_ADAPTER_CONFIG)
    prepared = adapter.prepare(
        AdapterContext(
            workspace=workspace,
            config_file="config.yaml",
            pdk_root=pdk_root,
            run_tag=vid,
            threads=threads,
        )
    )
    started = time.time()
    outcome = adapter.run()
    collected = adapter.collect()
    run_dir = Path(collected["run_dir"])
    metrics_path = run_dir / "final/metrics.json"
    raw = (
        json.loads(metrics_path.read_text(encoding="utf-8"))
        if metrics_path.is_file()
        else {}
    )
    metrics = _calibration_metrics(raw)
    gds = collected.get("primary_gds")
    passed = (
        outcome.returncode == 0
        and gds is not None
        and all(value is not None for value in metrics.values())
    )
    result.update(
        status="pass" if passed else "fail",
        flow={
            "returncode": outcome.returncode,
            "timed_out": bool(getattr(outcome, "timed_out", False)),
            "elapsed_seconds": time.time() - started,
            "command": list(prepared.command),
            "run_dir": _rel(run_dir),
            "gds_path": _rel(Path(gds)) if gds else None,
            "gds_sha256": sha256_file(Path(gds)) if gds else None,
        },
        calibration_metrics=metrics,
        raw_metric_subset={
            key: raw.get(key)
            for key in (
                "timing__setup__ws",
                "timing__hold__ws",
                "design__instance__area__stdcell",
                "power__total",
                "route__wirelength",
                "route__wirelength__estimated",
            )
        },
        elapsed_seconds=time.time() - started,
    )
    _write(result_path, result)
    return result


def aggregate(results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    passed = [item for item in results if item.get("status") == "pass"]
    if len(passed) >= 11:
        profile = calibrate_noise_profile(
            [item["calibration_metrics"] for item in passed],
            design_id="spm",
            pdk_id="sky130a",
            seed_set_ref="spm-11-variants-2026-12-22",
        )
    else:
        profile = {
            "design_id": "spm",
            "pdk_id": "sky130a",
            "method": "paired>=11",
            "n_runs": len(passed),
            "calibrated": False,
            "profiles": [],
            "reason": f"未获得 + 原因：{len(passed)} variants passed < 11",
        }
    profile.update(
        source_ref="real-librelane-spm-11-variants",
        boundary=(
            "spm 为本项目自建自验第二 demo；11 个等价变体仅改内部信号名，"
            "逐个通过 testbench 仿真后运行真实 SKY130A LibreLane Classic flow；"
            "T 为相对 v00 参考的实测指标差值区间 [T_low, T_high]"
        ),
        generated_at=_utc_now(),
        variants=[item.get("variant_id") for item in passed],
    )
    return profile


def run_all(
    *,
    workers: int = 2,
    threads: int = 2,
    force: bool = False,
    validate_only: bool = False,
    output_dir: Path = DEFAULT_OUTPUT,
    profile_path: Path = DEFAULT_PROFILE,
    calibration_path: Path = DEFAULT_CALIBRATION,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(
                run_variant,
                spec,
                output_dir=output_dir,
                threads=threads,
                force=force,
                validate_only=validate_only,
            ): spec
            for spec in VARIANT_SPECS
        }
        for future in as_completed(futures):
            results.append(future.result())
    results.sort(key=lambda item: item["variant_id"])
    if validate_only:
        return {"variants": results, "status": "validated" if all(
            item.get("status") == "validated" for item in results
        ) else "fail"}
    profile = aggregate(results)
    _write(profile_path, profile)
    calibration = {
        "schema_version": "1.0",
        "kind": "spm_noise_calibration",
        "generated_at": _utc_now(),
        "design_id": "spm",
        "pdk_id": "sky130a",
        "n_runs": len([item for item in results if item.get("status") == "pass"]),
        "status": "calibrated" if profile.get("calibrated") else "not_calibrated",
        "profile_path": _rel(profile_path),
        "variants": [
            {
                "variant_id": item["variant_id"],
                "status": item.get("status"),
                "simulation_passed": item.get("simulation_passed"),
                "calibration_metrics": item.get("calibration_metrics"),
            }
            for item in results
        ],
    }
    _write(calibration_path, calibration)
    return calibration


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_spm_noise_calibration")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    report = run_all(
        workers=args.workers,
        threads=args.threads,
        force=args.force,
        validate_only=args.validate_only,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.get("status") in ("calibrated", "validated") else 1


if __name__ == "__main__":
    raise SystemExit(main())
