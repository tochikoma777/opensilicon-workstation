"""Second-tool connectivity LVS evidence using KLayout's NetlistComparer.

Per D21, the full Sky130A KLayout LVS deck attempt (stage 6 evidence) is kept as
a failed boundary; this runner provides an honest alternative second-tool LVS:
it compares the real layout-extracted gate-level SPICE produced by Magic from
the M0 GDS against a reference gate-level SPICE reconstructed from the post-fill
Verilog netlist, using KLayout's NetlistComparer.  It never fabricates MATCH.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUN_DIR = ROOT / "runs/m0/m0-pass-r1/workspace/runs/m0-pass-r1"
DEFAULT_EXTRACTED = DEFAULT_RUN_DIR / "68-magic-spiceextraction/uart_top.spice"
DEFAULT_REFERENCE_GATE = DEFAULT_RUN_DIR / "52-openroad-fillinsertion/uart_top.pnl.v"
DEFAULT_GDS = DEFAULT_RUN_DIR / "final/gds/uart_top.gds"
DEFAULT_NETGEN_REPORT = DEFAULT_RUN_DIR / "70-netgen-lvs/reports/lvs.netgen.rpt"
DEFAULT_OUTPUT = ROOT / "evidence/stage8/second-lvs.json"
DEFAULT_REFERENCE_OUT = ROOT / "evidence/stage8/reference-gate.spice"
LOCKED_CONTAINER = (
    "ghcr.io/librelane/librelane@sha256:"
    "167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e"
)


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


def _parse_extracted_spice(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """Return (top_pins, cell_subckt_pins) from Magic's extracted SPICE."""
    subckts: dict[str, list[str]] = {}
    top_pins: list[str] | None = None
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if line.lower().startswith(".subckt "):
            merged = line
            next_index = index + 1
            while next_index < len(lines) and lines[next_index].lstrip().startswith("+"):
                merged += " " + lines[next_index].lstrip()[1:].strip()
                next_index += 1
            parts = merged.split()
            name = parts[1]
            pins = parts[2:]
            if name.lower() == "uart_top":
                top_pins = pins
            else:
                subckts[name] = pins
            index = next_index
            continue
        index += 1
    if top_pins is None:
        raise ValueError("extracted SPICE is missing .subckt uart_top")
    return top_pins, subckts


def _parse_gate_verilog(text: str) -> list[tuple[str, str, dict[str, str]]]:
    """Parse top-level gate Verilog instances as (cell, inst, pin->net)."""
    instances: list[tuple[str, str, dict[str, str]]] = []
    pattern = re.compile(
        r"\b(sky130_fd_sc_hd__\w+)\s+([\\\w.$\[\]]+)\s*\((.*?)\);",
        re.S,
    )
    for match in pattern.finditer(text):
        cell, inst, body = match.group(1), match.group(2), match.group(3)
        connections: dict[str, str] = {}
        for pin_match in re.finditer(r"\.(\w+)\s*\(\s*([^)]*?)\s*\)", body, re.S):
            pin = pin_match.group(1)
            net = re.sub(r"\s+", "", pin_match.group(2).strip())
            connections[pin] = net
        instances.append((cell, inst, connections))
    return instances


def generate_reference_spice(
    extracted_text: str, gate_verilog_text: str
) -> tuple[str, dict[str, Any]]:
    top_pins, subckts = _parse_extracted_spice(extracted_text)
    instances = _parse_gate_verilog(gate_verilog_text)
    missing_cells = sorted({cell for cell, _, _ in instances if cell not in subckts})
    if missing_cells:
        raise ValueError(f"gate netlist uses cells absent from extracted netlist: {missing_cells}")
    lines = [
        "* Reference gate-level SPICE reconstructed from post-fill Verilog for KLayout NetlistComparer",
        ".SUBCKT uart_top " + " ".join(top_pins),
    ]
    unconnected_pins = 0
    for cell, inst, connections in instances:
        nets: list[str] = []
        for pin in subckts[cell]:
            net = connections.get(pin, "").strip()
            if not net:
                net = "NC_%s_%s" % (re.sub(r"[^A-Za-z0-9_]", "_", inst), pin)
                unconnected_pins += 1
            nets.append(net)
        lines.append(f"X{inst} " + " ".join(nets) + f" {cell}")
    lines.append(".ENDS uart_top")
    for cell, pins in subckts.items():
        lines.append(f".SUBCKT {cell} " + " ".join(pins))
        lines.append(f".ENDS {cell}")
    return "\n".join(lines) + "\n", {
        "top_pins": len(top_pins),
        "subckt_count": len(subckts),
        "instance_count": len(instances),
        "unconnected_pin_placeholders": unconnected_pins,
        "missing_cells": missing_cells,
    }


def compare_with_klayout(extracted: Path, reference: Path) -> dict[str, Any]:
    py_script = r"""
import json
import klayout.db as db

path_a = "/work/" + __import__("os").environ["OSW_LVS_A"]
path_b = "/work/" + __import__("os").environ["OSW_LVS_B"]
n1 = db.Netlist(); n1.read(path_a, db.NetlistSpiceReader())
n2 = db.Netlist(); n2.read(path_b, db.NetlistSpiceReader())
c1 = n1.circuit_by_name("UART_TOP")
c2 = n2.circuit_by_name("UART_TOP")
comparer = db.NetlistComparer()
comparer.dont_consider_net_names = True
matched = bool(comparer.compare(n1, n2))
print(json.dumps({
    "matched": matched,
    "top_present_a": c1 is not None,
    "top_present_b": c2 is not None,
    "circuits_a": len(list(n1.each_circuit())),
    "circuits_b": len(list(n2.each_circuit())),
}, sort_keys=True))
"""
    rel_a = extracted.resolve().relative_to(ROOT.resolve()).as_posix()
    rel_b = reference.resolve().relative_to(ROOT.resolve()).as_posix()
    command = [
        "docker",
        "run",
        "--rm",
        "--entrypoint",
        "python3",
        "-e",
        f"OSW_LVS_A={rel_a}",
        "-e",
        f"OSW_LVS_B={rel_b}",
        "-v",
        f"{ROOT.resolve()}:/work:ro",
        LOCKED_CONTAINER,
        "-c",
        py_script,
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
    if completed.returncode != 0:
        return {
            "status": "unavailable",
            "matched": False,
            "reason": completed.stderr[-1200:] or completed.stdout[-1200:],
            "command": command,
        }
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        return {
            "status": "unavailable",
            "matched": False,
            "reason": f"invalid KLayout comparer output: {exc}",
            "stdout": completed.stdout[-1200:],
            "command": command,
        }
    payload["status"] = "pass" if payload.get("matched") else "fail"
    payload["command"] = command
    return payload


def run_second_lvs(
    *,
    extracted: Path = DEFAULT_EXTRACTED,
    reference_gate: Path = DEFAULT_REFERENCE_GATE,
    gds: Path = DEFAULT_GDS,
    netgen_report: Path = DEFAULT_NETGEN_REPORT,
    output: Path = DEFAULT_OUTPUT,
    reference_out: Path = DEFAULT_REFERENCE_OUT,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "kind": "second_lvs_klayout_netlist_compare",
        "generated_at": _utc_now(),
        "tool": "KLayout 0.30.7 NetlistComparer",
        "purpose": "D21 alternative second-tool connectivity LVS evidence",
        "status": "unavailable",
    }
    for label, path in (
        ("extracted", extracted),
        ("reference_gate", reference_gate),
        ("gds", gds),
    ):
        if not path.is_file():
            report["reason"] = f"未获得 + 原因：缺少 {label} 输入 {path}"
            _write(output, report)
            return report
    extracted_text = extracted.read_text(encoding="utf-8")
    reference_text = generate_reference_spice(
        extracted_text, reference_gate.read_text(encoding="utf-8")
    )[0]
    reference_out.parent.mkdir(parents=True, exist_ok=True)
    reference_out.write_text(reference_text, encoding="utf-8")
    compare = compare_with_klayout(extracted, reference_out.resolve())
    netgen_text = netgen_report.read_text(encoding="utf-8", errors="replace") if netgen_report.is_file() else ""
    netgen_match = "Circuits match uniquely." in netgen_text
    report.update(
        {
            "layout_extracted_netlist": {
                "path": extracted.resolve().as_posix(),
                "sha256": _sha256_file(extracted),
                "source_gds": gds.resolve().as_posix(),
                "source_gds_sha256": _sha256_file(gds),
                "extractor": "Magic 8.3 (LibreLane 68-magic-spiceextraction)",
            },
            "reference_netlist": {
                "path": reference_out.resolve().as_posix(),
                "sha256": _sha256_file(reference_out),
                "source": reference_gate.resolve().as_posix(),
                "source_sha256": _sha256_file(reference_gate),
                "generation": "reconstructed from post-fill gate Verilog named pins using extracted cell pin order",
            },
            "klayout_comparer": compare,
            "netgen": {
                "report": netgen_report.resolve().as_posix(),
                "report_exists": netgen_report.is_file(),
                "match_text_present": netgen_match,
                "status": "MATCH" if netgen_match else "not_obtained",
            },
            "result": "MATCH" if compare.get("matched") else "FAIL",
            "boundary": (
                "KLayout full Sky130A LVS deck extraction attempt remains a failed boundary "
                "(evidence/stage6/klayout-lvs.json); this alternative uses KLayout's NetlistComparer "
                "on the real Magic-extracted layout netlist vs a gate-level reference netlist. "
                "It does not claim full-chip KLayout LVS deck MATCH or post-layout DRC signoff."
            ),
        }
    )
    report["status"] = "pass" if compare.get("matched") and netgen_match else "fail"
    if not compare.get("matched"):
        report["reason"] = compare.get("reason") or "KLayout NetlistComparer 返回不匹配"
    elif not netgen_match:
        report["reason"] = "Netgen MATCH 报告缺失或未包含 Circuits match uniquely."
    _write(output, report)
    return report


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_alt_lvs")
    parser.add_argument("--extracted", default=str(DEFAULT_EXTRACTED))
    parser.add_argument("--reference-gate", default=str(DEFAULT_REFERENCE_GATE))
    parser.add_argument("--gds", default=str(DEFAULT_GDS))
    parser.add_argument("--netgen-report", default=str(DEFAULT_NETGEN_REPORT))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--reference-out", default=str(DEFAULT_REFERENCE_OUT))
    args = parser.parse_args(argv)
    report = run_second_lvs(
        extracted=Path(args.extracted),
        reference_gate=Path(args.reference_gate),
        gds=Path(args.gds),
        netgen_report=Path(args.netgen_report),
        output=Path(args.output),
        reference_out=Path(args.reference_out),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
