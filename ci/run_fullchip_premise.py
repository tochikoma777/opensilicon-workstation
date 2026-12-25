"""Bounded premise validation for Stage 9 L-7 full-chip signoff items.

Per D22, this runner only probes the Sky130A full-chip signoff steps skipped in
Stage 8 (filler/density, Magic/KLayout DRC, antenna, LVS extraction, Magic
streamout/XOR, seal ring).  It does not rerun the M0 core flow.  Every check
runs in the locked LibreLane container with an explicit stop-loss timeout; a
timeout is recorded as ``time_stop_loss`` and never reported as passed.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time
from typing import Any, Callable, Sequence

ROOT = Path(__file__).resolve().parents[1]
PDK_ROOT = ROOT / "pdk/volare/sky130/versions/8afc8346a57fe1ab7934ba5a6056ea8b43078e71"
PDK_DIGEST = "8afc8346a57fe1ab7934ba5a6056ea8b43078e71"
DEFAULT_GDS = (
    ROOT
    / "runs/stage8-sky130-fullchip/workspace/runs/sky130-fullchip/final/gds/uart_top_chip.gds"
)
DEFAULT_ARTIFACTS = ROOT / "runs/stage9-fullchip-premise"
DEFAULT_OUTPUT = ROOT / "evidence/stage9/fullchip-premise.json"
LOCKED_CONTAINER = (
    "ghcr.io/librelane/librelane@sha256:"
    "167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e"
)
MAGIC_RC = "/pdk/sky130A/libs.tech/magic/sky130A.magicrc"
SKY130A = "/pdk/sky130A"
GDS_NAME = "uart_top_chip.gds"


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _run_container(
    name: str,
    work_dir: Path,
    gds_dir: Path,
    script: str,
    timeout_s: int,
) -> dict[str, Any]:
    container_name = f"osw-fullchip-premise-{name}"
    subprocess.run(
        ["docker", "rm", "-f", container_name],
        capture_output=True,
        text=True,
        check=False,
    )
    command = [
        "docker",
        "run",
        "--rm",
        "--name",
        container_name,
        "--network",
        "none",
        "--entrypoint",
        "bash",
        "-e",
        "PDKPATH=/pdk/sky130A",
        "-e",
        "PDK_ROOT=/pdk",
        "-e",
        "PDK=sky130A",
        "-v",
        f"{PDK_ROOT.resolve()}:/pdk:ro",
        "-v",
        f"{work_dir.resolve()}:/work:rw",
        "-v",
        f"{gds_dir.resolve()}:/input:ro",
        LOCKED_CONTAINER,
        "-lc",
        script,
    ]
    logs_dir = work_dir.parent / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        subprocess.run(
            ["docker", "kill", container_name],
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            stdout, stderr = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
    elapsed = time.monotonic() - started
    subprocess.run(
        ["docker", "rm", "-f", container_name],
        capture_output=True,
        text=True,
        check=False,
    )
    (logs_dir / "stdout.log").write_text(stdout or "", encoding="utf-8")
    (logs_dir / "stderr.log").write_text(stderr or "", encoding="utf-8")
    return {
        "command": command,
        "returncode": process.returncode,
        "timed_out": timed_out,
        "elapsed_seconds": round(elapsed, 3),
        "stop_loss_seconds": timeout_s,
        "stdout_tail": (stdout or "")[-1200:],
        "stderr_tail": (stderr or "")[-1200:],
        "stdout_log": (logs_dir / "stdout.log").as_posix(),
        "stderr_log": (logs_dir / "stderr.log").as_posix(),
    }


def _status(entry: dict[str, Any], *, completed: bool) -> str:
    if entry["timed_out"]:
        return "time_stop_loss"
    if entry["returncode"] == 0 and completed:
        return "completed"
    return "failed"


def _has_output(entry: dict[str, Any], path: Path, *, min_bytes: int = 1) -> bool:
    return path.is_file() and path.stat().st_size >= min_bytes


def _seal_ring(artifacts: Path, timeout_s: int) -> dict[str, Any]:
    work = artifacts / "seal_ring" / "work"
    work.mkdir(parents=True, exist_ok=True)
    script = (
        "cd /work && python3 /pdk/sky130A/libs.tech/magic/seal_ring_generator/"
        "sky130_gen_sealring.py 100 100 /work -force"
    )
    entry = _run_container("seal_ring", work, artifacts, script, timeout_s)
    gds = work / "advSeal_6um_gen.gds"
    entry["status"] = _status(entry, completed=_has_output(entry, gds, min_bytes=1024))
    entry["artifact"] = gds.as_posix()
    entry["note"] = "100x100 um sample only; placement into full-chip GDS not attempted"
    return entry


def _magic_drc(artifacts: Path, timeout_s: int, *, gds: Path) -> dict[str, Any]:
    work = artifacts / "magic_drc" / "work"
    work.mkdir(parents=True, exist_ok=True)
    gds_copy = work / GDS_NAME
    if not gds_copy.is_file():
        gds_copy.write_bytes(gds.read_bytes())
    script = (
        "cd /work && python3 /pdk/sky130A/libs.tech/magic/run_standard_drc.py "
        f"{GDS_NAME}"
    )
    entry = _run_container("magic_drc", work, gds.parent, script, timeout_s)
    report = work / "uart_top_chip_drc.txt"
    entry["status"] = _status(entry, completed=_has_output(entry, report))
    entry["report"] = report.as_posix() if report.is_file() else None
    entry["report_bytes"] = report.stat().st_size if report.is_file() else 0
    return entry


def _klayout_drc(artifacts: Path, timeout_s: int, *, gds: Path) -> dict[str, Any]:
    work = artifacts / "klayout_drc" / "work"
    work.mkdir(parents=True, exist_ok=True)
    if not (work / GDS_NAME).is_file():
        (work / GDS_NAME).write_bytes(gds.read_bytes())
    script = (
        "cd /work && klayout -b -zz "
        f"-rd input=/work/{GDS_NAME} -rd report=/work/drc.klayout.lyrdb "
        "-r /pdk/sky130A/libs.tech/klayout/drc/sky130A.lydrc"
    )
    entry = _run_container("klayout_drc", work, gds.parent, script, timeout_s)
    report = work / "drc.klayout.lyrdb"
    entry["status"] = _status(entry, completed=_has_output(entry, report))
    entry["report"] = report.as_posix() if report.is_file() else None
    entry["report_bytes"] = report.stat().st_size if report.is_file() else 0
    return entry


def _magic_check(
    name: str,
    script_name: str,
    report_name: str,
    artifacts: Path,
    timeout_s: int,
    *,
    gds: Path,
) -> dict[str, Any]:
    work = artifacts / name / "work"
    work.mkdir(parents=True, exist_ok=True)
    if not (work / GDS_NAME).is_file():
        (work / GDS_NAME).write_bytes(gds.read_bytes())
    script = f"cd /work && python3 /pdk/sky130A/libs.tech/magic/{script_name} {GDS_NAME}"
    entry = _run_container(name, work, gds.parent, script, timeout_s)
    report = work / report_name
    entry["status"] = _status(entry, completed=_has_output(entry, report))
    entry["report"] = report.as_posix() if report.is_file() else None
    entry["report_bytes"] = report.stat().st_size if report.is_file() else 0
    return entry


def _magic_antenna(artifacts: Path, timeout_s: int, *, gds: Path) -> dict[str, Any]:
    work = artifacts / "magic_antenna" / "work"
    work.mkdir(parents=True, exist_ok=True)
    if not (work / GDS_NAME).is_file():
        (work / GDS_NAME).write_bytes(gds.read_bytes())
    tcl = (
        f"gds read /work/{GDS_NAME}\n"
        "load uart_top_chip\n"
        "select top cell\n"
        "expand\n"
        "extract do local\n"
        "extract no all\n"
        "extract all\n"
        "antennacheck\n"
        "quit\n"
    )
    (work / "antenna.tcl").write_text(tcl, encoding="utf-8")
    script = f"cd /work && magic -dnull -noconsole -rcfile {MAGIC_RC} /work/antenna.tcl"
    entry = _run_container("magic_antenna", work, gds.parent, script, timeout_s)
    completed = entry["returncode"] == 0 and not entry["timed_out"] and bool(entry["stdout_tail"].strip())
    entry["status"] = _status(entry, completed=completed)
    if entry["status"] == "completed":
        entry["report"] = entry["stdout_log"]
        entry["report_bytes"] = Path(entry["stdout_log"]).stat().st_size
    else:
        entry["report"] = None
        entry["report_bytes"] = 0
    return entry


def _magic_fill(artifacts: Path, timeout_s: int, *, gds: Path) -> dict[str, Any]:
    work = artifacts / "magic_fill" / "work"
    work.mkdir(parents=True, exist_ok=True)
    if not (work / GDS_NAME).is_file():
        (work / GDS_NAME).write_bytes(gds.read_bytes())
    script = (
        "cd /work && python3 /pdk/sky130A/libs.tech/magic/generate_fill.py "
        f"{GDS_NAME}"
    )
    entry = _run_container("magic_fill", work, gds.parent, script, timeout_s)
    patterns = sorted(path.name for path in work.glob("*_fill_pattern_*.gds"))
    entry["generated_patterns"] = patterns
    entry["completed"] = bool(entry["returncode"] == 0 and not entry["timed_out"])
    entry["status"] = "completed" if entry["completed"] else (
        "time_stop_loss" if entry["timed_out"] else "failed"
    )
    return entry


def _magic_spice_extraction(artifacts: Path, timeout_s: int, *, gds: Path) -> dict[str, Any]:
    work = artifacts / "magic_spice_extraction" / "work"
    work.mkdir(parents=True, exist_ok=True)
    if not (work / GDS_NAME).is_file():
        (work / GDS_NAME).write_bytes(gds.read_bytes())
    tcl = (
        "gds read /work/" + GDS_NAME + "\n"
        "load uart_top_chip\n"
        "select top cell\n"
        "expand\n"
        "extract do local\n"
        "extract no capacitance\n"
        "extract no coupling\n"
        "extract no resistance\n"
        "extract no adjust\n"
        "extract all\n"
        "ext2spice lvs\n"
        "ext2spice -o /work/uart_top_chip.spice\n"
        "quit\n"
    )
    (work / "extract.tcl").write_text(tcl, encoding="utf-8")
    spice = work / "uart_top_chip.spice"
    if spice.exists():
        spice.unlink()
    script = (
        "cd /work && magic -dnull -noconsole -rcfile "
        f"{MAGIC_RC} /work/extract.tcl"
    )
    entry = _run_container("magic_spice_extraction", work, gds.parent, script, timeout_s)
    entry["status"] = _status(entry, completed=_has_output(entry, spice, min_bytes=1024))
    entry["artifact"] = spice.as_posix() if spice.is_file() else None
    entry["artifact_bytes"] = spice.stat().st_size if spice.is_file() else 0
    return entry


def _magic_streamout(artifacts: Path, timeout_s: int, *, gds: Path) -> dict[str, Any]:
    run_dir = ROOT / "runs/stage8-sky130-fullchip/workspace/runs/sky130-fullchip"
    work = artifacts / "magic_streamout" / "work"
    work.mkdir(parents=True, exist_ok=True)
    def_path = run_dir / "final/def/uart_top_chip.def"
    (work / "uart_top_chip.def").write_bytes(def_path.read_bytes())
    (work / "pad_sites.lef").write_bytes(
        (ROOT / "demo/uart_apb/sky130_chip/pad_sites.lef").read_bytes()
    )
    tcl = f"""
set pdk {SKY130A}
gds noduplicates true
gds readonly true
gds read $pdk/libs.ref/sky130_fd_sc_hd/gds/sky130_fd_sc_hd.gds
gds read $pdk/libs.ref/sky130_fd_io/gds/sky130_fd_io.gds
gds read $pdk/libs.ref/sky130_fd_io/gds/sky130_ef_io.gds
lef read $pdk/libs.ref/sky130_fd_sc_hd/techlef/sky130_fd_sc_hd__nom.tlef
lef read $pdk/libs.ref/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef
lef read $pdk/libs.ref/sky130_fd_sc_hd/lef/sky130_ef_sc_hd.lef
lef read $pdk/libs.ref/sky130_fd_io/lef/sky130_ef_io.lef
lef read /work/pad_sites.lef
def read /work/uart_top_chip.def
load uart_top_chip
select top cell
gds write /work/magic.gds
quit
"""
    (work / "streamout.tcl").write_text(tcl, encoding="utf-8")
    out_gds = work / "magic.gds"
    if out_gds.exists():
        out_gds.unlink()
    script = (
        "cd /work && magic -dnull -noconsole -rcfile "
        f"{MAGIC_RC} /work/streamout.tcl"
    )
    entry = _run_container("magic_streamout", work, gds.parent, script, timeout_s)
    entry["status"] = _status(entry, completed=_has_output(entry, out_gds, min_bytes=1024))
    entry["artifact"] = out_gds.as_posix() if out_gds.is_file() else None
    entry["artifact_bytes"] = out_gds.stat().st_size if out_gds.is_file() else 0
    return entry


def _xor_self_check(artifacts: Path, timeout_s: int, *, gds: Path) -> dict[str, Any]:
    work = artifacts / "xor" / "work"
    work.mkdir(parents=True, exist_ok=True)
    if not (work / GDS_NAME).is_file():
        (work / GDS_NAME).write_bytes(gds.read_bytes())
    py_script = (
        "import json\n"
        "import klayout.db as db\n"
        f"a = db.Layout(); a.read('/work/{GDS_NAME}')\n"
        f"b = db.Layout(); b.read('/work/{GDS_NAME}')\n"
        "count = 0\n"
        "cells = 0\n"
        "for li in a.layer_indexes():\n"
        "    info = a.get_info(li)\n"
        "    lb = b.find_layer(info)\n"
        "    if lb is None:\n"
        "        continue\n"
        "    ra = db.Region(a.top_cell().begin_shapes_rec(li))\n"
        "    rb = db.Region(b.top_cell().begin_shapes_rec(lb))\n"
        "    if not ra.is_empty() or not rb.is_empty():\n"
        "        cells += 1\n"
        "    count += ra.xor(rb).count()\n"
        "print(json.dumps({'xor_difference_count': count, 'layers_compared': cells, "
        "'cells_a': a.cells(), 'cells_b': b.cells()}))\n"
    )
    (work / "xor_self.py").write_text(py_script, encoding="utf-8")
    script = "cd /work && python3 /work/xor_self.py"
    entry = _run_container("xor", work, gds.parent, script, timeout_s)
    entry["status"] = (
        "completed"
        if entry["returncode"] == 0
        and not entry["timed_out"]
        and '"xor_difference_count": 0' in entry["stdout_tail"]
        else ("time_stop_loss" if entry["timed_out"] else "failed")
    )
    entry["note"] = (
        "Self-XOR sanity check on the existing KLayout fullchip GDS only; "
        "Magic-vs-KLayout XOR depends on Magic streamout output."
    )
    return entry


def _xor_compare(artifacts: Path, timeout_s: int, *, gds: Path) -> dict[str, Any]:
    work = artifacts / "xor_compare" / "work"
    work.mkdir(parents=True, exist_ok=True)
    magic_gds = artifacts / "magic_streamout" / "work" / "magic.gds"
    if not magic_gds.is_file() or magic_gds.stat().st_size < 1024:
        return {
            "status": "unavailable",
            "premise": "dependency_unavailable",
            "reason": "Magic streamout did not produce magic.gds within stop-loss",
            "stop_loss_seconds": timeout_s,
        }
    (work / "klayout.gds").write_bytes(gds.read_bytes())
    (work / "magic.gds").write_bytes(magic_gds.read_bytes())
    py_script = (
        "import json\n"
        "import klayout.db as db\n"
        "a = db.Layout(); a.read('/work/klayout.gds')\n"
        "b = db.Layout(); b.read('/work/magic.gds')\n"
        "count = 0\n"
        "layers = 0\n"
        "for li in a.layer_indexes():\n"
        "    info = a.get_info(li)\n"
        "    lb = b.find_layer(info)\n"
        "    if lb is None:\n"
        "        continue\n"
        "    ra = db.Region(a.top_cell().begin_shapes_rec(li))\n"
        "    rb = db.Region(b.top_cell().begin_shapes_rec(lb))\n"
        "    if not ra.is_empty() or not rb.is_empty():\n"
        "        layers += 1\n"
        "    count += ra.xor(rb).count()\n"
        "print(json.dumps({'xor_difference_count': count, 'layers_compared': layers, "
        "'top_a': a.top_cell().name, 'top_b': b.top_cell().name}))\n"
    )
    (work / "xor_compare.py").write_text(py_script, encoding="utf-8")
    entry = _run_container(
        "xor_compare", work, gds.parent, "cd /work && python3 /work/xor_compare.py", timeout_s
    )
    entry["status"] = (
        "completed"
        if entry["returncode"] == 0 and not entry["timed_out"] and '"top_a"' in entry["stdout_tail"]
        else ("time_stop_loss" if entry["timed_out"] else "failed")
    )
    return entry


def _netgen_lvs(artifacts: Path, timeout_s: int, *, gds: Path) -> dict[str, Any]:
    extracted = artifacts / "magic_spice_extraction" / "work" / "uart_top_chip.spice"
    if not extracted.is_file() or extracted.stat().st_size < 1024:
        return {
            "status": "unavailable",
            "premise": "dependency_unavailable",
            "reason": "Magic spice extraction did not produce uart_top_chip.spice within stop-loss",
            "stop_loss_seconds": timeout_s,
        }
    pnl = ROOT / "runs/stage8-sky130-fullchip/workspace/runs/sky130-fullchip/final/pnl/uart_top_chip.pnl.v"
    work = artifacts / "netgen_lvs" / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "layout.spice").write_bytes(extracted.read_bytes())
    (work / "source.v").write_bytes(pnl.read_bytes())
    report = work / "lvs.rpt"
    if report.exists():
        report.unlink()
    lvs_script = """set circuit1 [readnet spice /work/layout.spice]
set circuit2 [readnet verilog /dev/null]
readnet spice /pdk/sky130A/libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice $circuit2
readnet spice /pdk/sky130A/libs.ref/sky130_fd_io/spice/sky130_fd_io.spice $circuit2
readnet verilog /work/source.v $circuit2
lvs "$circuit1 uart_top_chip" "$circuit2 uart_top_chip" __SETUP__ /work/lvs.rpt -blackbox -json
"""
    (work / "lvs_script.lvs").write_text(lvs_script, encoding="utf-8")
    script = (
        "cd /work && python3 - <<'PY' && netgen -batch source /work/lvs_script.lvs\n"
        "import os\n"
        "from pathlib import Path\n"
        "import librelane\n"
        "setup = os.path.join(os.path.dirname(librelane.__file__), 'scripts/netgen/setup.tcl')\n"
        "p = Path('/work/lvs_script.lvs')\n"
        "p.write_text(p.read_text().replace('__SETUP__', setup))\n"
        "PY"
    )
    entry = _run_container("netgen_lvs", work, gds.parent, script, timeout_s)
    report = work / "lvs.rpt"
    report_text = report.read_text(encoding="utf-8", errors="replace") if report.is_file() else ""
    entry["status"] = _status(entry, completed=_has_output(entry, report))
    entry["report"] = report.as_posix() if report.is_file() else None
    entry["report_bytes"] = report.stat().st_size if report.is_file() else 0
    entry["netgen_match_text_present"] = "Circuits match uniquely." in report_text
    entry["netgen_mismatch_text_present"] = "Netlists don't match" in report_text or "do not match" in report_text.lower()
    return entry


def _klayout_lvs_deck(artifacts: Path, timeout_s: int, *, gds: Path) -> dict[str, Any]:
    extracted = artifacts / "magic_spice_extraction" / "work" / "uart_top_chip.spice"
    if not extracted.is_file() or extracted.stat().st_size < 1024:
        return {
            "status": "unavailable",
            "premise": "dependency_unavailable",
            "reason": "Magic spice extraction did not produce uart_top_chip.spice within stop-loss",
            "stop_loss_seconds": timeout_s,
        }
    work = artifacts / "klayout_lvs" / "work"
    work.mkdir(parents=True, exist_ok=True)
    if not (work / GDS_NAME).is_file():
        (work / GDS_NAME).write_bytes(gds.read_bytes())
    (work / "schematic.spice").write_bytes(extracted.read_bytes())
    report = work / "uart_top_chip.lvsdb"
    if report.exists():
        report.unlink()
    script = (
        "cd /work && klayout -b -zz -r /pdk/sky130A/libs.tech/klayout/lvs/sky130.lvs "
        f"-rd input=/work/{GDS_NAME} -rd schematic=/work/schematic.spice "
        "-rd report=/work/uart_top_chip.lvsdb -rd target_netlist=/work/extracted.cir "
        "-rd thr=2 -rd lvs_sub=VGND"
    )
    entry = _run_container("klayout_lvs", work, gds.parent, script, timeout_s)
    report = work / "uart_top_chip.lvsdb"
    entry["status"] = _status(entry, completed=_has_output(entry, report))
    entry["report"] = report.as_posix() if report.is_file() else None
    entry["report_bytes"] = report.stat().st_size if report.is_file() else 0
    return entry


def run_premise(
    *,
    gds: Path = DEFAULT_GDS,
    artifacts: Path = DEFAULT_ARTIFACTS,
    output: Path = DEFAULT_OUTPUT,
    timeout_s: int = 60,
    overrides: dict[str, int] | None = None,
    only: Sequence[str] | None = None,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "kind": "stage9_fullchip_premise_validation",
        "generated_at": _utc_now(),
        "pdk_id": "sky130A",
        "pdk_digest": PDK_DIGEST,
        "gds": gds.resolve().as_posix(),
        "gds_sha256": _sha256_file(gds) if gds.is_file() else None,
        "gds_bytes": gds.stat().st_size if gds.is_file() else None,
        "locked_container": LOCKED_CONTAINER,
        "stop_loss_seconds_default": timeout_s,
        "scope": "full-chip skipped signoff items only; M0 core flow not rerun",
        "checks": {},
    }
    if not gds.is_file():
        report["status"] = "unavailable"
        report["reason"] = f"未获得 + 原因：缺少 fullchip GDS {gds}"
        _write(output, report)
        return report
    artifacts.mkdir(parents=True, exist_ok=True)

    per_check_timeouts = {
        "seal_ring_generator": timeout_s,
        "magic_drc": timeout_s,
        "klayout_drc": timeout_s,
        "magic_antenna": timeout_s,
        "magic_density": timeout_s,
        "magic_fill": timeout_s,
        "magic_spice_extraction": timeout_s,
        "magic_streamout": timeout_s,
        "klayout_xor_self_check": timeout_s,
        "xor_compare": timeout_s,
        "netgen_lvs": timeout_s,
        "klayout_lvs_deck": timeout_s,
    }
    overrides = dict(overrides or {})
    per_check_timeouts.update({k: int(v) for k, v in overrides.items() if k in per_check_timeouts})
    checks: dict[str, Callable[[], dict[str, Any]]] = {
        "seal_ring_generator": lambda: _seal_ring(artifacts, per_check_timeouts["seal_ring_generator"]),
        "magic_drc": lambda: _magic_drc(artifacts, per_check_timeouts["magic_drc"], gds=gds),
        "klayout_drc": lambda: _klayout_drc(artifacts, per_check_timeouts["klayout_drc"], gds=gds),
        "magic_antenna": lambda: _magic_antenna(artifacts, per_check_timeouts["magic_antenna"], gds=gds),
        "magic_density": lambda: _magic_check(
            "magic_density", "check_density.py", "uart_top_chip_density.txt", artifacts, per_check_timeouts["magic_density"], gds=gds
        ),
        "magic_fill": lambda: _magic_fill(artifacts, per_check_timeouts["magic_fill"], gds=gds),
        "magic_spice_extraction": lambda: _magic_spice_extraction(artifacts, per_check_timeouts["magic_spice_extraction"], gds=gds),
        "magic_streamout": lambda: _magic_streamout(artifacts, per_check_timeouts["magic_streamout"], gds=gds),
        "klayout_xor_self_check": lambda: _xor_self_check(artifacts, per_check_timeouts["klayout_xor_self_check"], gds=gds),
        "xor_compare": lambda: _xor_compare(artifacts, per_check_timeouts["xor_compare"], gds=gds),
        "netgen_lvs": lambda: _netgen_lvs(artifacts, per_check_timeouts["netgen_lvs"], gds=gds),
        "klayout_lvs_deck": lambda: _klayout_lvs_deck(artifacts, per_check_timeouts["klayout_lvs_deck"], gds=gds),
    }
    selected = list(only) if only else list(checks)
    existing: dict[str, Any] = {}
    if output.is_file() and only:
        try:
            existing = json.loads(output.read_text(encoding="utf-8")).get("checks") or {}
        except json.JSONDecodeError:
            existing = {}
    report["checks"] = dict(existing) if only else {}
    report["stop_loss_seconds_by_check"] = per_check_timeouts
    for name in selected:
        entry = checks[name]()
        entry["stop_loss_seconds"] = per_check_timeouts[name]
        entry["premise"] = _premise_verdict(name, entry)
        report["checks"][name] = entry
    report["status"] = "completed"
    _write(output, report)
    return report


def _premise_verdict(name: str, entry: dict[str, Any]) -> str:
    status = entry.get("status")
    if status == "completed":
        if name == "seal_ring_generator":
            return "feasible_on_sample"
        return "runs_within_stop_loss"
    if status == "time_stop_loss":
        return "exceeds_stop_loss_boundary"
    return "failed_or_unavailable_within_stop_loss"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_fullchip_premise")
    parser.add_argument("--gds", default=str(DEFAULT_GDS))
    parser.add_argument("--artifacts", default=str(DEFAULT_ARTIFACTS))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--only", default="", help="comma-separated check names to rerun")
    parser.add_argument(
        "--timeout-check",
        action="append",
        default=[],
        metavar="NAME=SECONDS",
        help="per-check stop-loss override",
    )
    args = parser.parse_args(argv)
    overrides = {}
    for item in args.timeout_check:
        name, sep, value = item.partition("=")
        if not sep:
            parser.error(f"invalid --timeout-check: {item}")
        overrides[name] = int(value)
    report = run_premise(
        gds=Path(args.gds),
        artifacts=Path(args.artifacts),
        output=Path(args.output),
        timeout_s=args.timeout,
        overrides=overrides,
        only=[item for item in args.only.split(",") if item],
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.get("status") == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
