"""Real Sky130A full-chip pad-ring attempt through locked LibreLane Chip flow.

Uses the locked Sky130A PDK (volare digest 8afc8346...) with the sky130_fd_io
(``sky130_ef_io``) pad cells.  The pad ring is assembled by LibreLane's
``OpenROAD.PadRing`` step from the wrapper in ``demo/uart_apb/sky130_chip``.

Honest on failure/unavailable; never fabricates GDS or pass results.  Heavy
post-route checks (filler/density/DRC/LVS) are substituted out for this
runtime-bounded pad-ring evidence run and recorded as not executed, not passed.
"""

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

import yaml

from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG
from adapters.sandbox import SandboxPolicy, build_sandbox_command
from ci.m0_flow import sha256_file

ROOT = Path(__file__).resolve().parents[1]
PDK_ROOT = ROOT / "pdk/volare/sky130/versions/8afc8346a57fe1ab7934ba5a6056ea8b43078e71"
PDK_ID = "sky130A"
PDK_DIGEST = "8afc8346a57fe1ab7934ba5a6056ea8b43078e71"
DEFAULT_WORK = ROOT / "runs/stage8-sky130-fullchip"
DEFAULT_OUTPUT = ROOT / "evidence/stage8/sky130-fullchip.json"
LOCKED_CONTAINER = (
    "ghcr.io/librelane/librelane@sha256:"
    "167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e"
)
TOP_WRAPPER = ROOT / "demo/uart_apb/sky130_chip/uart_top_chip.v"


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _pin_report() -> dict[str, Any]:
    text = TOP_WRAPPER.read_text(encoding="utf-8")
    wrapper = text.split("module uart_top_chip", 1)[1].split(");", 1)[0]
    ports: list[str] = []
    bits = 0
    for line in wrapper.splitlines():
        line = line.strip().rstrip(",")
        match = re.search(r"inout wire (?:\[(\d+):0\] )?(\w+_PAD)$", line)
        if not match:
            continue
        width = int(match.group(1)) + 1 if match.group(1) else 1
        ports.append(f"{match.group(2)}[{width - 1}:0]" if width > 1 else match.group(2))
        bits += width
    pad_instances = sorted(set(re.findall(r"sky130_ef_io__\w+ (\w+_pad)", text)))
    return {
        "top_ports": ports,
        "top_port_bit_count": bits,
        "signal_pad_instances": bits,
        "power_pad_instances": [p for p in pad_instances if p in ("vdd_pad", "vss_pad", "iovdd_pad", "iovss_pad")],
        "total_pad_instances_expected": len(pad_instances),
    }


def prepare_workspace(workspace: Path, *, threads: int = 2) -> Path:
    workspace = workspace.resolve()
    if workspace.exists():
        raise FileExistsError(f"workspace exists: {workspace}")
    (workspace / "rtl").mkdir(parents=True)
    (workspace / "tb").mkdir(parents=True)
    demo = ROOT / "demo/uart_apb"
    for source in sorted((demo / "rtl").glob("*.v")):
        shutil.copy2(source, workspace / "rtl" / source.name)
    for source in sorted((demo / "tb").glob("*.v")):
        shutil.copy2(source, workspace / "tb" / source.name)
    chip = demo / "sky130_chip"
    shutil.copy2(chip / "uart_top_chip.v", workspace / "rtl/uart_top_chip.v")
    for name in ("chip_top.sdc", "config.yaml", "pad_sites.lef", "pad_blackbox.v"):
        shutil.copy2(chip / name, workspace / name)
    config_path = workspace / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["ROUTING_CORES"] = threads
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return workspace


def build_command(
    workspace: Path, pdk_root: Path, run_tag: str, *, threads: int = 2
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
        "--pdk",
        PDK_ID,
        "--scl",
        "sky130_fd_sc_hd",
        "--jobs",
        str(threads),
        "--hide-progress-bar",
        "--run-tag",
        run_tag,
        "/work/config.yaml",
    ]
    return list(build_sandbox_command(policy, args))


def _inspect_gds(gds_path: Path) -> dict[str, Any]:
    """Inspect GDS top cell and pad/corner cell instances inside locked container."""
    script = r"""
import json, os
import klayout.db as db
layout = db.Layout()
layout.read(os.environ["OSW_GDS"])
names = sorted(set(cell.name for cell in layout.each_cell()))
top_cells = [cell.name for cell in layout.top_cells()]
if "uart_top_chip" in top_cells:
    top = layout.cell("uart_top_chip")
elif top_cells:
    top = layout.cell(top_cells[0])
else:
    top = layout.top_cell()
instances = []
for cell in layout.each_cell():
    for inst in cell.each_inst():
        instances.append(inst.cell.name)
direct_instances = [inst.cell.name for inst in top.each_inst()]
pad_names = [n for n in names if "pad" in n.lower() and "corner" not in n.lower()]
pad_instance_count = sum(1 for n in instances if "pad" in n.lower() and "corner" not in n.lower())
direct_pad_instance_count = sum(1 for n in direct_instances if "pad" in n.lower() and "corner" not in n.lower())
corner_names = [n for n in names if "corner" in n.lower()]
corner_instance_count = sum(1 for n in instances if "corner" in n.lower())
print(json.dumps({
    "top_cell": top.name,
    "top_cells": top_cells,
    "cell_count": len(names),
    "instance_count": len(instances),
    "layer_count": len(layout.layer_indices()),
    "pad_cell_names": pad_names[:50],
    "corner_cell_names": corner_names[:20],
    "pad_instance_count": pad_instance_count,
    "direct_pad_instance_count": direct_pad_instance_count,
    "direct_instance_count": len(direct_instances),
    "corner_instance_count": corner_instance_count,
    "has_pad_ring": bool(direct_pad_instance_count >= 79 or (pad_instance_count > 0 and pad_names)),
    "has_corner_pad": bool(corner_instance_count > 0 or corner_names),
}, ensure_ascii=False, sort_keys=True))
"""
    command = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--entrypoint",
        "python3",
        "-e",
        f"OSW_GDS=/work/{gds_path.name}",
        "-v",
        f"{gds_path.parent.resolve()}:/work:ro",
        LOCKED_CONTAINER,
        "-c",
        script,
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
    if completed.returncode != 0:
        return {"status": "unavailable", "reason": completed.stderr[-800:] or completed.stdout[-800:]}
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        return {"status": "unavailable", "reason": f"invalid inspection output: {exc}"}
    payload["status"] = "ok"
    return payload


def run_fullchip(
    *,
    work_dir: Path = DEFAULT_WORK,
    pdk_root: Path = PDK_ROOT,
    output: Path = DEFAULT_OUTPUT,
    threads: int = 2,
    timeout_min: int = 30,
    run_tag: str = "sky130-fullchip",
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "kind": "sky130_fullchip",
        "generated_at": _utc_now(),
        "pdk_id": PDK_ID,
        "pdk_digest": PDK_DIGEST,
        "pdk_root": pdk_root.as_posix(),
        "work_dir": work_dir.as_posix(),
        "run_tag": run_tag,
        "flow": "Chip (PadRing; SealRing script unavailable for sky130A -> skipped)",
        "std_cell_library": "sky130_fd_sc_hd",
        "pad_cell_library": "sky130_fd_io (sky130_ef_io)",
        "pin_report": _pin_report(),
        "status": "fail",
    }
    if not (pdk_root / PDK_ID / "libs.ref/sky130_fd_io/lef/sky130_ef_io.lef").is_file():
        report.update(
            status="unavailable",
            reason=f"未获得 + 原因：Sky130A PDK or sky130_fd_io missing under {pdk_root}",
        )
        _write(output, report)
        return report
    workspace = work_dir / "workspace"
    if workspace.exists():
        raise FileExistsError(f"workspace exists: {workspace}")
    work_dir.mkdir(parents=True, exist_ok=True)
    prepare_workspace(workspace, threads=threads)
    command = build_command(workspace, pdk_root, run_tag, threads=threads)
    report["command"] = command
    config_data = yaml.safe_load((workspace / "config.yaml").read_text(encoding="utf-8"))
    report["substituting_steps"] = (
        (config_data.get("meta") or {}).get("substituting_steps")
        if isinstance(config_data, dict)
        else None
    )
    stdout_log = work_dir / "flow.stdout.log"
    stderr_log = work_dir / "flow.stderr.log"
    started = time.time()
    try:
        completed = subprocess.run(
            command,
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=timeout_min * 60,
            check=False,
        )
        returncode = completed.returncode
        stdout = completed.stdout
        stderr = completed.stderr
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        returncode = -1
        stdout = (exc.stdout or "").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = (exc.stderr or "").decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        timed_out = True
    elapsed = time.time() - started
    stdout_log.write_text(stdout, encoding="utf-8")
    stderr_log.write_text(stderr, encoding="utf-8")
    run_dir = workspace / "runs" / run_tag
    gds_candidates = sorted(run_dir.glob("final/gds/*.gds")) if run_dir.is_dir() else []
    if not gds_candidates and run_dir.is_dir():
        gds_candidates = sorted(run_dir.rglob("*.gds"))
    gds_path = gds_candidates[0] if gds_candidates else None
    metrics_path = run_dir / "final/metrics.json"
    raw_metrics = (
        json.loads(metrics_path.read_text(encoding="utf-8"))
        if metrics_path.is_file()
        else {}
    )
    report.update(
        returncode=returncode,
        timed_out=timed_out,
        elapsed_seconds=elapsed,
        stdout_log=stdout_log.as_posix(),
        stderr_log=stderr_log.as_posix(),
        run_dir=run_dir.as_posix(),
        gds_path=gds_path.as_posix() if gds_path else None,
        gds_sha256=sha256_file(gds_path) if gds_path else None,
        area_report={
            "die_area_um2": raw_metrics.get("design__die__area"),
            "core_area_um2": raw_metrics.get("design__core__area"),
            "instance_area_um2": raw_metrics.get("design__instance__area"),
            "stdcell_area_um2": raw_metrics.get("design__instance__area__stdcell"),
        },
        metrics_subset={
            key: raw_metrics.get(key)
            for key in (
                "design__instance__area",
                "design__die__area",
                "design__core__area",
                "timing__setup__ws",
                "timing__hold__ws",
                "timing__setup_vio__count",
                "timing__hold_vio__count",
                "design__max_slew_violation__count",
                "design__max_cap_violation__count",
                "design__max_fanout_violation__count",
                "route__drc_errors",
                "magic__drc_error__count",
                "klayout__drc_error__count",
                "design__lvs_error__count",
                "design__xor_difference__count",
            )
        },
        stderr_tail=stderr[-1500:],
    )
    if gds_path is not None:
        report["gds_inspection"] = _inspect_gds(gds_path)
    else:
        report["gds_inspection"] = {
            "status": "unavailable",
            "reason": stderr[-1000:] or stdout[-1000:] or "no GDS produced",
        }
    flow_ok = returncode == 0 and gds_path is not None
    pad_ok = bool((report.get("gds_inspection") or {}).get("has_pad_ring"))
    report["pad_ring_present"] = pad_ok
    report["seal_ring_present"] = False
    report["seal_ring_note"] = "sky130A PDK has no KLAYOUT_SEALRING_SCRIPT; KLayout.SealRing skipped"
    if flow_ok and pad_ok:
        report["status"] = "pass"
        report["reason"] = "LibreLane Chip flow produced GDS with sky130_fd_io pad ring instances"
    elif flow_ok:
        report["status"] = "fail"
        report["reason"] = "GDS produced but pad ring markers not detected"
    else:
        report["status"] = "fail"
        report["reason"] = (
            f"LibreLane Chip flow failed (returncode={returncode}, gds={gds_path}); see stderr_tail"
        )
    _write(output, report)
    return report


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_sky130_fullchip")
    parser.add_argument("--work-dir", default=str(DEFAULT_WORK))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--timeout-min", type=int, default=30)
    parser.add_argument("--run-tag", default="sky130-fullchip")
    args = parser.parse_args(argv)
    report = run_fullchip(
        work_dir=Path(args.work_dir),
        output=Path(args.output),
        threads=args.threads,
        timeout_min=args.timeout_min,
        run_tag=args.run_tag,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
