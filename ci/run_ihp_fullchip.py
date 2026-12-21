"""Real IHP SG13G2 full-chip attempt through locked LibreLane Chip flow.

Locked PDK commit c4b8b4e5e7a05f375cca3815d51b3a37721fbf5c (IHP-Open-PDK).
Uses LibreLane Chip flow (PadRing + SealRing) with sg13g2_stdcell/sg13g2_io.
Honest on failure/unavailable; never fabricates GDS or pass results.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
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
PDK_VERSION_DIR = (
    ROOT
    / "pdk/volare/ihp_sg13g2/versions/c4b8b4e5e7a05f375cca3815d51b3a37721fbf5c"
)
PDK_ID = "ihp-sg13g2"
PDK_DIGEST = "c4b8b4e5e7a05f375cca3815d51b3a37721fbf5c"
DEFAULT_WORK = ROOT / "runs/m3-ihp-fullchip"
DEFAULT_OUTPUT = ROOT / "evidence/m3/ihp-fullchip.json"


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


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
    chip = demo / "ihp_chip"
    shutil.copy2(chip / "uart_top_chip.v", workspace / "rtl" / "uart_top_chip.v")
    for name in ("chip_top.sdc", "config.yaml"):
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
        "sg13g2_stdcell",
        "--pad",
        "sg13g2_io",
        "--jobs",
        str(threads),
        "--hide-progress-bar",
        "--run-tag",
        run_tag,
        "/work/config.yaml",
    ]
    return list(build_sandbox_command(policy, args))


def _inspect_gds(gds_path: Path) -> dict[str, Any]:
    """Inspect GDS top-level cells/pads/seal-ring markers inside locked container."""
    script = r"""
import json, os, sys
import klayout.db as db
layout = db.Layout()
layout.read(os.environ["OSW_GDS"])
cells = [cell.name for cell in layout.each_cell()]
top = layout.top_cell()
layer_count = len(layout.layer_indices())
instances = []
for cell in layout.each_cell():
    for inst in cell.each_inst():
        instances.append(inst.cell.name)
names = sorted(set(cells))
pad_cells = [name for name in names if "iopad" in name.lower() or "pad" in name.lower()]
corner_cells = [name for name in names if "corner" in name.lower()]
seal_cells = [name for name in names if "seal" in name.lower()]
print(json.dumps({
    "top_cell": top.name,
    "cell_count": len(names),
    "instance_count": len(instances),
    "layer_count": layer_count,
    "pad_cell_names": pad_cells[:50],
    "corner_cell_names": corner_cells[:20],
    "seal_cell_names": seal_cells[:20],
    "pad_instance_count": sum(1 for n in instances if "iopad" in n.lower()),
    "corner_instance_count": sum(1 for n in instances if "corner" in n.lower()),
    "seal_instance_count": sum(1 for n in instances if "seal" in n.lower()),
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
        "ghcr.io/librelane/librelane@sha256:167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e",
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
    payload["has_pad_ring"] = bool(payload["pad_instance_count"] or payload["pad_cell_names"])
    payload["has_seal_ring"] = bool(payload["seal_instance_count"] or payload["seal_cell_names"])
    return payload


def run_fullchip(
    *,
    work_dir: Path = DEFAULT_WORK,
    pdk_root: Path = PDK_VERSION_DIR,
    output: Path = DEFAULT_OUTPUT,
    threads: int = 2,
    timeout_min: int = 30,
    run_tag: str = "ihp-fullchip",
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "kind": "ihp_fullchip",
        "generated_at": _utc_now(),
        "pdk_id": PDK_ID,
        "pdk_digest": PDK_DIGEST,
        "pdk_root": pdk_root.as_posix(),
        "work_dir": work_dir.as_posix(),
        "run_tag": run_tag,
        "flow": "Chip (PadRing + SealRing)",
        "std_cell_library": "sg13g2_stdcell",
        "pad_cell_library": "sg13g2_io",
        "status": "fail",
    }
    if not (pdk_root / PDK_ID).is_dir():
        report.update(
            status="unavailable",
            reason=f"未获得 + 原因：IHP PDK root missing {pdk_root / PDK_ID}",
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
        metrics_subset={
            key: raw_metrics.get(key)
            for key in (
                "design__instance__area",
                "design__die__area",
                "design__core__area",
                "timing__setup__ws",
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
    seal_ok = bool((report.get("gds_inspection") or {}).get("has_seal_ring"))
    report["pad_ring_present"] = pad_ok
    report["seal_ring_present"] = seal_ok
    if flow_ok and pad_ok and seal_ok:
        report["status"] = "pass"
        report["reason"] = "LibreLane Chip flow produced GDS with pad ring and seal ring markers"
    elif flow_ok:
        report["status"] = "fail"
        report["reason"] = (
            "GDS produced but pad/seal ring markers not both detected "
            f"(pad={pad_ok}, seal={seal_ok})"
        )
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
    parser = argparse.ArgumentParser(prog="python -m ci.run_ihp_fullchip")
    parser.add_argument("--work-dir", default=str(DEFAULT_WORK))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--timeout-min", type=int, default=30)
    parser.add_argument("--run-tag", default="ihp-fullchip")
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
