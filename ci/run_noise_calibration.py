"""Real B-1 noise calibration: 11 equivalent uart_apb variants through LibreLane.

Equivalent variants: reference + file reorder + module/instance renames +
internal signal renames. Every variant must pass the M0 testbench simulation
before its real LibreLane flow is run. Results feed ci.noise.calibrate_noise_profile.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Mapping, Sequence

import yaml

from adapters.base import AdapterContext
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG, LibreLaneAdapter
from ci.m0_flow import prepare_workspace, sha256_file, write_json
from ci.m0_pipeline import run_simulation
from ci.noise import calibrate_noise_profile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "evidence/m3/noise-runs"
DEFAULT_PROFILE = ROOT / "evidence/m3/noise-profile.json"
DEFAULT_CALIBRATION = ROOT / "evidence/m3/noise-calibration.json"
IHP_PDK_ROOT = (
    ROOT
    / "pdk/volare/ihp_sg13g2/versions/c4b8b4e5e7a05f375cca3815d51b3a37721fbf5c"
)
PDK_TARGETS: dict[str, dict[str, Any]] = {
    "sky130a": {
        "pdk_id": "sky130a",
        "config_source": ROOT / "demo/uart_apb/config.yaml",
        "pdk_root": ROOT / "pdk",
        "run_root": ROOT / "runs/noise-calibration",
        "output": DEFAULT_OUTPUT,
        "profile": DEFAULT_PROFILE,
        "calibration": DEFAULT_CALIBRATION,
        "seed_set_ref": "uart_apb-11-variants-2026-12-21",
        "boundary": (
            "真实 uart_apb×SKY130A 等价变体（文件顺序/模块实例重命名/内部信号重命名）"
            "逐次通过 M0 testbench 仿真后运行的 LibreLane Classic flow；"
            "T 为相对 v00 参考运行的实测指标差值区间 [T_low, T_high]"
        ),
    },
    "ihp_sg13g2": {
        "pdk_id": "ihp_sg13g2",
        "config_source": ROOT / "demo/uart_apb/config_ihp_sg13g2.yaml",
        "pdk_root": IHP_PDK_ROOT,
        "run_root": ROOT / "runs/stage6/noise-calibration-ihp_sg13g2",
        "output": ROOT / "evidence/stage6/ihp-noise-uart-apb",
        "profile": ROOT / "evidence/stage6/noise-profile-ihp_sg13g2.json",
        "calibration": ROOT / "evidence/stage6/noise-calibration-ihp_sg13g2.json",
        "seed_set_ref": "uart_apb-ihp_sg13g2-11-variants-2026-12-22",
        "boundary": (
            "真实 uart_apb×IHP SG13G2 等价变体（文件顺序/模块实例重命名/内部信号重命名）"
            "逐次通过 M0 testbench 仿真后运行的 LibreLane Classic flow；"
            "T 为相对 v00 参考运行的实测指标差值区间 [T_low, T_high]"
        ),
    },
}
RTL_FILES = ("rtl/fifo.v", "rtl/uart_tx.v", "rtl/uart_rx.v", "rtl/uart_top.v")
DEFAULT_ORDER = ["dir::rtl/fifo.v", "dir::rtl/tx.v", "dir::rtl/uart_rx.v", "dir::rtl/uart_top.v"]


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _order(*names: str) -> list[str]:
    mapping = {
        "fifo": "dir::rtl/fifo.v",
        "tx": "dir::rtl/uart_tx.v",
        "rx": "dir::rtl/uart_rx.v",
        "top": "dir::rtl/uart_top.v",
    }
    return [mapping[name] for name in names]


VARIANT_SPECS: list[dict[str, Any]] = [
    {
        "id": "v00",
        "label": "reference",
        "order": _order("fifo", "tx", "rx", "top"),
        "renames": {},
    },
    {
        "id": "v01",
        "label": "file-order-reversed",
        "order": _order("top", "rx", "tx", "fifo"),
        "renames": {},
    },
    {
        "id": "v02",
        "label": "rename-tx-module-and-instance",
        "order": _order("fifo", "tx", "rx", "top"),
        "renames": {
            "rtl/uart_tx.v": {"osw_uart_tx": "osw_uart_tx_v02"},
            "rtl/uart_top.v": {
                "osw_uart_tx": "osw_uart_tx_v02",
                "tx_engine": "tx_engine_v02",
            },
        },
    },
    {
        "id": "v03",
        "label": "rename-rx-module-and-instance",
        "order": _order("fifo", "tx", "rx", "top"),
        "renames": {
            "rtl/uart_rx.v": {"osw_uart_rx": "osw_uart_rx_v03"},
            "rtl/uart_top.v": {
                "osw_uart_rx": "osw_uart_rx_v03",
                "rx_engine": "rx_engine_v03",
            },
        },
    },
    {
        "id": "v04",
        "label": "rename-fifo-module-and-instances",
        "order": _order("fifo", "tx", "rx", "top"),
        "renames": {
            "rtl/fifo.v": {"osw_fifo": "osw_fifo_v04"},
            "rtl/uart_top.v": {
                "osw_fifo": "osw_fifo_v04",
                "tx_fifo": "tx_fifo_v04",
                "rx_fifo": "rx_fifo_v04",
            },
        },
    },
    {
        "id": "v05",
        "label": "rename-tx-internal-signals",
        "order": _order("fifo", "tx", "rx", "top"),
        "renames": {
            "rtl/uart_tx.v": {
                "div_count": "div_count_v05",
                "bit_index": "bit_index_v05",
                "shift_reg": "shift_reg_v05",
                "eff_div": "eff_div_v05",
                "baud_reload": "baud_reload_v05",
            }
        },
    },
    {
        "id": "v06",
        "label": "rename-rx-internal-signals",
        "order": _order("fifo", "tx", "rx", "top"),
        "renames": {
            "rtl/uart_rx.v": {
                "div_count": "div_count_v06",
                "bit_index": "bit_index_v06",
                "shift_reg": "shift_reg_v06",
                "rx_meta": "rx_meta_v06",
                "rx_sync": "rx_sync_v06",
                "state": "state_v06",
                "eff_div": "eff_div_v06",
                "full_reload": "full_reload_v06",
                "half_reload": "half_reload_v06",
            }
        },
    },
    {
        "id": "v07",
        "label": "rename-fifo-internal-signals",
        "order": _order("fifo", "tx", "rx", "top"),
        "renames": {
            "rtl/fifo.v": {
                "write_ptr": "write_ptr_v07",
                "read_ptr": "read_ptr_v07",
                "memory": "memory_v07",
                "do_push": "do_push_v07",
                "do_pop": "do_pop_v07",
            }
        },
    },
    {
        "id": "v08",
        "label": "rename-top-internal-signals",
        "order": _order("fifo", "tx", "rx", "top"),
        "renames": {
            "rtl/uart_top.v": {
                "word_addr": "word_addr_v08",
                "ctrl_reg": "ctrl_reg_v08",
                "baud_reg": "baud_reg_v08",
                "apb_write": "apb_write_v08",
                "apb_read": "apb_read_v08",
            }
        },
    },
    {
        "id": "v09",
        "label": "all-module-instance-renames-and-order",
        "order": _order("rx", "top", "tx", "fifo"),
        "renames": {
            "rtl/fifo.v": {"osw_fifo": "osw_fifo_v09"},
            "rtl/uart_tx.v": {"osw_uart_tx": "osw_uart_tx_v09"},
            "rtl/uart_rx.v": {"osw_uart_rx": "osw_uart_rx_v09"},
            "rtl/uart_top.v": {
                "osw_fifo": "osw_fifo_v09",
                "osw_uart_tx": "osw_uart_tx_v09",
                "osw_uart_rx": "osw_uart_rx_v09",
                "tx_fifo": "tx_fifo_v09",
                "rx_fifo": "rx_fifo_v09",
                "tx_engine": "tx_engine_v09",
                "rx_engine": "rx_engine_v09",
            },
        },
    },
    {
        "id": "v10",
        "label": "all-internal-renames-and-order",
        "order": _order("tx", "fifo", "top", "rx"),
        "renames": {
            "rtl/uart_tx.v": {
                "div_count": "div_count_v10",
                "bit_index": "bit_index_v10",
                "shift_reg": "shift_reg_v10",
            },
            "rtl/uart_rx.v": {
                "div_count": "div_count_v10",
                "bit_index": "bit_index_v10",
                "shift_reg": "shift_reg_v10",
                "rx_meta": "rx_meta_v10",
                "rx_sync": "rx_sync_v10",
            },
            "rtl/fifo.v": {
                "write_ptr": "write_ptr_v10",
                "read_ptr": "read_ptr_v10",
                "memory": "memory_v10",
            },
            "rtl/uart_top.v": {
                "word_addr": "word_addr_v10",
                "ctrl_reg": "ctrl_reg_v10",
                "baud_reg": "baud_reg_v10",
            },
        },
    },
]


def _apply_renames(workspace: Path, renames: Mapping[str, Mapping[str, str]]) -> None:
    for relative, mapping in renames.items():
        path = workspace / relative
        text = path.read_text(encoding="utf-8")
        for old, new in mapping.items():
            updated, count = re.subn(rf"\b{re.escape(old)}\b", new, text)
            if count == 0:
                raise RuntimeError(f"rename target not found: {relative}:{old}")
            text = updated
        path.write_text(text, encoding="utf-8")


def materialize_variant(
    spec: Mapping[str, Any],
    workspace: Path,
    *,
    threads: int,
    config_source: Path,
) -> None:
    prepare_workspace(workspace, threads=threads)
    config_path = workspace / "config.yaml"
    config = yaml.safe_load(config_source.read_text(encoding="utf-8"))
    config["VERILOG_FILES"] = list(spec["order"])
    config["ROUTING_CORES"] = threads
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    _apply_renames(workspace, spec.get("renames") or {})


def _calibration_metrics(raw: Mapping[str, Any]) -> dict[str, float | None]:
    def number(key: str) -> float | None:
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    wns = number("timing__setup__ws")
    clock_period = 20.0
    return {
        "effective_clock_period_ns": (clock_period - wns) if wns is not None else None,
        "wns_ns": wns,
        "area_um2": number("design__instance__area"),
        "power_proxy_mw": (
            number("power__total") * 1000.0 if number("power__total") is not None else None
        ),
        "wire_length_um": number("route__wirelength") or number("route__wirelength__estimated"),
    }


def run_variant(
    spec: Mapping[str, Any],
    *,
    root: Path = ROOT,
    pdk_id: str = "sky130a",
    config_source: Path | None = None,
    pdk_root: Path | None = None,
    run_root_base: Path | None = None,
    output_dir: Path = DEFAULT_OUTPUT,
    threads: int = 2,
    force: bool = False,
    validate_only: bool = False,
) -> dict[str, Any]:
    target = PDK_TARGETS[pdk_id]
    config_source = config_source or Path(target["config_source"])
    pdk_root = Path(pdk_root or target["pdk_root"])
    run_root_base = Path(run_root_base or target["run_root"])
    variant_id = str(spec["id"])
    result_path = output_dir / f"{variant_id}.json"
    if result_path.is_file() and not force:
        existing = json.loads(result_path.read_text(encoding="utf-8"))
        if existing.get("status") == "pass":
            return existing
    run_root = run_root_base / variant_id
    workspace = run_root / "workspace"
    if workspace.exists():
        if not force:
            raise FileExistsError(f"workspace exists without result, use --force: {workspace}")
        import shutil

        shutil.rmtree(workspace)
    materialize_variant(
        spec, workspace, threads=threads, config_source=config_source
    )
    started = time.time()
    sim = run_simulation(workspace, pdk_root, variant_id)
    result: dict[str, Any] = {
        "schema_version": "1.0",
        "variant_id": variant_id,
        "label": spec["label"],
        "order": list(spec["order"]),
        "renames": spec.get("renames") or {},
        "pdk_id": pdk_id,
        "design_id": "uart_apb",
        "threads": threads,
        "simulation_passed": bool(sim.get("passed")),
        "simulation_detail": {
            "returncode": sim.get("returncode"),
            "elapsed_seconds": sim.get("elapsed_seconds"),
        },
        "started_at": _utc_now(),
        "workspace": _rel(workspace, root),
    }
    if not sim.get("passed"):
        result.update(status="fail", error="variant simulation failed")
        result["elapsed_seconds"] = time.time() - started
        _write_result(result_path, result)
        return result
    if validate_only:
        result.update(status="validated", elapsed_seconds=time.time() - started)
        return result
    adapter = LibreLaneAdapter(DEFAULT_ADAPTER_CONFIG)
    context = AdapterContext(
        workspace=workspace,
        config_file="config.yaml",
        pdk_root=pdk_root.resolve(),
        run_tag=variant_id,
        threads=threads,
    )
    prepared = adapter.prepare(context)
    flow_started = time.time()
    outcome = adapter.run()
    flow_elapsed = time.time() - flow_started
    collected = adapter.collect()
    run_dir = Path(collected["run_dir"])
    metrics_path = run_dir / "final/metrics.json"
    raw_metrics = (
        json.loads(metrics_path.read_text(encoding="utf-8"))
        if metrics_path.is_file()
        else {}
    )
    calibration_metrics = _calibration_metrics(raw_metrics)
    passed = (
        outcome.returncode == 0
        and collected.get("primary_gds") is not None
        and all(value is not None for value in calibration_metrics.values())
    )
    result.update(
        status="pass" if passed else "fail",
        flow={
            "returncode": outcome.returncode,
            "timed_out": bool(getattr(outcome, "timed_out", False)),
            "elapsed_seconds": flow_elapsed,
            "run_dir": _rel(run_dir, root),
            "primary_gds": _rel(Path(collected["primary_gds"]), root)
            if collected.get("primary_gds")
            else None,
            "command": list(prepared.command),
        },
        calibration_metrics=calibration_metrics,
        raw_metric_subset={
            key: raw_metrics.get(key)
            for key in (
                "timing__setup__ws",
                "design__instance__area",
                "power__total",
                "route__wirelength",
                "route__wirelength__estimated",
                "design__die__area",
                "design__core__area",
                "design__instance__count",
            )
        },
        elapsed_seconds=time.time() - started,
    )
    if not passed:
        result["error"] = (
            f"flow returncode={outcome.returncode}, gds={collected.get('primary_gds')}, "
            f"metrics_complete={all(v is not None for v in calibration_metrics.values())}"
        )
    if run_dir.is_dir():
        gds = collected.get("primary_gds")
        if gds and Path(gds).is_file():
            result["gds_sha256"] = sha256_file(Path(gds))
    _write_result(result_path, result)
    return result


def _rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _write_result(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def aggregate(
    results: Sequence[Mapping[str, Any]], *, pdk_id: str = "sky130a"
) -> dict[str, Any]:
    target = PDK_TARGETS[pdk_id]
    passed = [item for item in results if item.get("status") == "pass"]
    profile = calibrate_noise_profile(
        [item["calibration_metrics"] for item in passed],
        design_id="uart_apb",
        pdk_id=pdk_id,
        seed_set_ref=str(target["seed_set_ref"]),
    ) if len(passed) >= 11 else {
        "design_id": "uart_apb",
        "pdk_id": pdk_id,
        "method": "paired>=11",
        "n_runs": len(passed),
        "calibrated": False,
        "profiles": [],
        "reason": f"{len(passed)} variants passed < 11",
    }
    profile.update(
        source_ref="real-librelane-11-variants",
        boundary=str(target["boundary"]),
        generated_at=_utc_now(),
        variants=[item.get("variant_id") for item in passed],
    )
    calibration = {
        "schema_version": "1.0",
        "kind": "noise_calibration",
        "generated_at": _utc_now(),
        "design_id": "uart_apb",
        "pdk_id": pdk_id,
        "method": "paired>=11 equivalent variants (real LibreLane runs)",
        "required_runs": 11,
        "n_runs": len(passed),
        "status": "calibrated" if profile.get("calibrated") else "not_obtained",
        "profile": profile,
        "variants": [
            {
                "variant_id": item.get("variant_id"),
                "label": item.get("label"),
                "status": item.get("status"),
                "simulation_passed": item.get("simulation_passed"),
                "flow": item.get("flow"),
                "calibration_metrics": item.get("calibration_metrics"),
                "error": item.get("error"),
            }
            for item in results
        ],
        "fixture_profile_accepted": False,
    }
    return {"profile": profile, "calibration": calibration}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_noise_calibration")
    parser.add_argument("--pdk", choices=sorted(PDK_TARGETS), default="sky130a")
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--profile-output", default=None)
    parser.add_argument("--calibration-output", default=None)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--variants", default="0-10")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    target = PDK_TARGETS[args.pdk]
    output_dir = Path(args.output_dir or target["output"])
    profile_output = Path(args.profile_output or target["profile"])
    calibration_output = Path(
        args.calibration_output or target["calibration"]
    )
    if "-" in args.variants:
        start, end = (int(part) for part in args.variants.split("-", 1))
        selected = list(range(start, end + 1))
    else:
        selected = [int(part) for part in args.variants.split(",") if part.strip()]
    results: list[dict[str, Any]] = []
    if args.validate_only or args.workers <= 1:
        for index in selected:
            result = run_variant(
                VARIANT_SPECS[index],
                pdk_id=args.pdk,
                output_dir=output_dir,
                threads=args.threads,
                force=args.force,
                validate_only=args.validate_only,
            )
            results.append(result)
            print(json.dumps({k: result.get(k) for k in ("variant_id", "status", "simulation_passed", "error")}, ensure_ascii=False), flush=True)
    else:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {
                pool.submit(
                    run_variant,
                    VARIANT_SPECS[index],
                    pdk_id=args.pdk,
                    output_dir=output_dir,
                    threads=args.threads,
                    force=args.force,
                    validate_only=False,
                ): index
                for index in selected
            }
            for future in as_completed(futures):
                result = future.result()
                results.append(result)
                print(json.dumps({k: result.get(k) for k in ("variant_id", "status", "simulation_passed", "elapsed_seconds", "error")}, ensure_ascii=False), flush=True)
    if args.validate_only:
        return 0 if all(item.get("status") == "validated" for item in results) else 1
    all_results = []
    for spec in VARIANT_SPECS:
        path = output_dir / f"{spec['id']}.json"
        if path.is_file():
            all_results.append(json.loads(path.read_text(encoding="utf-8")))
    aggregate_result = aggregate(all_results, pdk_id=args.pdk)
    _write_result(profile_output, aggregate_result["profile"])
    _write_result(calibration_output, aggregate_result["calibration"])
    print(json.dumps(aggregate_result["profile"], ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if aggregate_result["profile"].get("calibrated") else 1


if __name__ == "__main__":
    raise SystemExit(main())
