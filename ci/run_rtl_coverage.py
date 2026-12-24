"""Collect real RTL line/condition/branch/toggle/FSM coverage with Verilator.

This runner uses the locked LibreLane container (Verilator 5.044) and the demo's
Verilog testbench. It intentionally reports RTL coverage only (not Python test
coverage), and keeps the generated coverage.dat / sim.log as evidence.

FSM coverage is collected by injecting a small monitor into a copy of the
testbench according to ``demo/<design>/rtl_coverage_fsm.json``; the original
demo RTL/testbench are not modified.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Mapping, Sequence

from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DESIGN = "uart_apb"
DEFAULT_OUTPUT = ROOT / "evidence/rtl-coverage/uart_apb.json"
DEFAULT_THRESHOLD = 90.0
COVERAGE_LINE = re.compile(r"^C '(.*)' (\d+)$")


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def parse_verilator_coverage(
    text: str, *, rtl_prefix: str = "rtl/"
) -> dict[str, Any]:
    """Parse verilator_coverage .dat text into per-type percentages."""
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    files: dict[str, dict[str, list[int]]] = defaultdict(
        lambda: defaultdict(lambda: [0, 0])
    )
    for line in text.splitlines():
        match = COVERAGE_LINE.match(line)
        if not match:
            continue
        key, count_text = match.group(1), match.group(2)
        fields: dict[str, str] = {}
        for chunk in key.split("\x01"):
            if "\x02" in chunk:
                name, value = chunk.split("\x02", 1)
                fields[name] = value
        file_name = fields.get("f", "")
        if not file_name.startswith(rtl_prefix):
            continue
        coverage_type = fields.get("t", "unknown")
        hit = 1 if int(count_text) > 0 else 0
        counts[coverage_type][0] += 1
        counts[coverage_type][1] += hit
        files[file_name][coverage_type][0] += 1
        files[file_name][coverage_type][1] += hit

    def rate(totals: Sequence[int]) -> float | None:
        total, hit = totals
        return round(hit / total * 100.0, 2) if total else None

    line_total, line_hit = counts["line"]
    branch_total, branch_hit = counts["branch"]
    expr_total, expr_hit = counts["expr"]
    toggle_total, toggle_hit = counts["toggle"]
    line_condition_total = line_total + branch_total + expr_total
    line_condition_hit = line_hit + branch_hit + expr_hit
    return {
        "raw_point_counts": {
            "line": {"total": line_total, "covered": line_hit},
            "branch": {"total": branch_total, "covered": branch_hit},
            "expr": {"total": expr_total, "covered": expr_hit},
            "toggle": {"total": toggle_total, "covered": toggle_hit},
        },
        "line_percent": rate(counts["line"]),
        "branch_percent": rate(counts["branch"]),
        "condition_percent": rate(counts["expr"]),
        "toggle_percent": rate(counts["toggle"]),
        "line_condition_percent": (
            round(line_condition_hit / line_condition_total * 100.0, 2)
            if line_condition_total
            else None
        ),
        "files": {
            name: {
                coverage_type: {
                    "total": totals[0],
                    "covered": totals[1],
                    "percent": rate(totals),
                }
                for coverage_type, totals in sorted(types.items())
            }
            for name, types in sorted(files.items())
        },
    }


def parse_fsm_output(text: str, fsm_spec: Mapping[str, Any]) -> dict[str, Any]:
    """Parse OSW_FSM_COV lines emitted by the injected testbench monitor."""
    result: dict[str, Any] = {}
    for index, spec in enumerate(fsm_spec.get("fsms", [])):
        name = str(spec.get("name", f"fsm{index}"))
        states = spec.get("states", {})
        transitions = spec.get("transitions", [])
        match = re.search(
            rf"OSW_FSM_COV\s+{index}\s+states=([01]+)\s+transitions=([01]+)", text
        )
        if not match:
            result[name] = {
                "status": "unavailable",
                "reason": "未获得 + 原因：未在仿真输出中找到 FSM 监控结果",
            }
            continue
        seen_states = match.group(1)[::-1]
        seen_trans = match.group(2)[::-1]
        visited = [state for state in states if int(state) < len(seen_states) and seen_states[int(state)] == "1"]
        transition_hits = []
        for idx, pair in enumerate(transitions):
            transition_hits.append(
                idx < len(seen_trans) and seen_trans[idx] == "1"
            )
        result[name] = {
            "states_total": len(states),
            "states_visited": len(visited),
            "states_covered": visited,
            "state_percent": round(len(visited) / len(states) * 100.0, 2)
            if states
            else None,
            "transitions_total": len(transitions),
            "transitions_covered": sum(1 for item in transition_hits if item),
            "transition_percent": round(
                sum(1 for item in transition_hits if item) / len(transitions) * 100.0, 2
            )
            if transitions
            else None,
            "transition_hits": transition_hits,
        }
    return result


def _fsm_monitor_verilog(fsm_spec: Mapping[str, Any]) -> str:
    """Generate Verilog monitor fragments for the testbench copy."""
    lines: list[str] = []
    for index, spec in enumerate(fsm_spec.get("fsms", [])):
        scope = str(spec.get("scope", "dut"))
        signal = str(spec.get("state_signal", "state"))
        width = int(spec.get("width", 2))
        state_bits = max(1, len(spec.get("states", {})) or 1)
        trans_count = max(1, len(spec.get("transitions", [])) or 1)
        path = f"{scope}.{signal}"
        lines.extend(
            [
                f"    reg [{state_bits - 1}:0] osw_fsm{index}_seen_states = 0;",
                f"    reg [{trans_count - 1}:0] osw_fsm{index}_seen_trans = 0;",
                f"    reg [{width - 1}:0] osw_fsm{index}_prev = 0;",
                "    always @(posedge clk) begin",
                "        if (resetn) begin",
                f"            osw_fsm{index}_seen_states[{path}] <= 1'b1;",
            ]
        )
        for t_idx, pair in enumerate(spec.get("transitions", [])):
            src, dst = int(pair[0]), int(pair[1])
            lines.append(
                f"            if (osw_fsm{index}_prev == {width}'d{src} && {path} == {width}'d{dst}) begin "
                f"osw_fsm{index}_seen_trans[{t_idx}] <= 1'b1; end"
            )
        lines.extend(
            [
                f"            osw_fsm{index}_prev <= {path};",
                "        end",
                "    end",
            ]
        )
    return "\n".join(lines)


def _inject_monitor(testbench_text: str, fsm_spec: Mapping[str, Any]) -> str:
    monitor = _fsm_monitor_verilog(fsm_spec)
    display_lines = []
    for index, _spec in enumerate(fsm_spec.get("fsms", [])):
        display_lines.append(
            f'        $display("OSW_FSM_COV {index} states=%b transitions=%b", '
            f"osw_fsm{index}_seen_states, osw_fsm{index}_seen_trans);"
        )
    display = "\n".join(display_lines)
    if "integer errors = 0;" in testbench_text:
        testbench_text = testbench_text.replace(
            "integer errors = 0;", monitor + "\n    integer errors = 0;", 1
        )
        if "if (errors == 0) begin" in testbench_text:
            testbench_text = testbench_text.replace(
                "if (errors == 0) begin",
                display + "\n        if (errors == 0) begin",
                1,
            )
        return testbench_text
    # Fallback: insert before endmodule (designs without shared tb structure).
    return testbench_text.replace(
        "endmodule", monitor + "\n" + display + "\nendmodule", 1
    )


def _docker_command(
    workspace: Path, *, image: str, design: str, timeout_seconds: int
) -> list[str]:
    seccomp = ROOT / "deploy/sandbox/seccomp.json"
    uid = os.getuid()
    gid = os.getgid()
    top = "tb_uart" if design == "uart_apb" else "tb_uart"
    rtl_files = " ".join(
        [
            "rtl/fifo.v",
            "rtl/uart_tx.v",
            "rtl/uart_rx.v",
            "rtl/uart_top.v",
        ]
    )
    tb_file = "tb_cov.v"
    script = f"""
set -e
export PATH="$(ls -d /nix/store/*gcc-wrapper*/bin 2>/dev/null | head -1):$PATH"
VROOT="$(dirname "$(dirname "$(readlink -f "$(command -v verilator)")")")/share/verilator"
mkdir -p obj_dir sim
verilator --binary --coverage-line --coverage-expr --coverage-toggle --top-module {top} -Wno-fatal {rtl_files} {tb_file} -Mdir obj_dir > verilator_build.log 2>&1 || true
test -f obj_dir/V{top}.mk
g++ -std=c++20 -O2 -DVL_TIME_CONTEXT -Iobj_dir -I"$VROOT/include" -I"$VROOT/include/vltstd" obj_dir/*.cpp "$VROOT/include/verilated.cpp" "$VROOT/include/verilated_cov.cpp" "$VROOT/include/verilated_timing.cpp" "$VROOT/include/verilated_threads.cpp" -pthread -o obj_dir/V{top} > verilator_compile.log 2>&1
./obj_dir/V{top} +verilator+coverage+file+/work/coverage.dat > sim.log 2>&1
grep -q "SIM PASS errors=0" sim.log
"""
    args = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt",
        "no-new-privileges",
        "--security-opt",
        f"seccomp={seccomp}",
        "--user",
        f"{uid}:{gid}",
        "--pids-limit=256",
        "--memory=8g",
        "--cpus=4.0",
        "--ulimit",
        "nofile=1024:1024",
        "--env",
        "HOME=/tmp",
        "--workdir",
        "/work",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=1g",
        "--mount",
        f"type=bind,source={workspace.resolve()},target=/work",
        image,
        "bash",
        "-c",
        script,
    ]
    return args


def run_rtl_coverage(
    *,
    design: str = DEFAULT_DESIGN,
    workspace: Path | str | None = None,
    output: Path | str = DEFAULT_OUTPUT,
    threshold: float = DEFAULT_THRESHOLD,
    rtl_dir: Path | str | None = None,
    testbench: Path | str | None = None,
) -> dict[str, Any]:
    demo = ROOT / "demo" / design
    design_rtl = Path(rtl_dir) if rtl_dir is not None else demo / "rtl"
    tb_path = (
        Path(testbench)
        if testbench is not None
        else demo / "tb" / f"tb_{design.split('_')[0]}.v"
    )
    if not tb_path.is_file():
        # Known demo naming convention: uart_apb -> tb_uart.v
        tb_path = demo / "tb" / "tb_uart.v"
    testbench = tb_path
    fsm_spec_path = demo / "rtl_coverage_fsm.json"
    fsm_spec = (
        json.loads(fsm_spec_path.read_text(encoding="utf-8"))
        if fsm_spec_path.is_file()
        else {"design_id": design, "fsms": []}
    )
    workspace_path = (
        Path(workspace)
        if workspace is not None
        else ROOT / "runs/rtl-coverage" / design / "workspace"
    )
    if workspace_path.exists():
        shutil.rmtree(workspace_path)
    (workspace_path / "rtl").mkdir(parents=True)
    (workspace_path / "sim").mkdir(parents=True)
    for file in sorted(design_rtl.glob("*.v")):
        shutil.copy2(file, workspace_path / "rtl" / file.name)
    tb_text = testbench.read_text(encoding="utf-8")
    (workspace_path / "tb_cov.v").write_text(
        _inject_monitor(tb_text, fsm_spec), encoding="utf-8"
    )
    shutil.copy2(testbench, workspace_path / "tb_uart.v")
    # Ensure the container user can write workspace files.
    for item in workspace_path.rglob("*"):
        try:
            item.chmod(item.stat().st_mode | 0o777)
        except OSError:
            pass

    adapter = load_adapter_config(DEFAULT_ADAPTER_CONFIG, require_locked=True)
    image = f"{adapter.container['image']}@{adapter.image_digest}"
    command = _docker_command(workspace_path, image=image, design=design, timeout_seconds=120)
    started = datetime.now(timezone.utc)
    completed = subprocess.run(
        command, capture_output=True, text=True, timeout=300, check=False
    )
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    (workspace_path / "runner.stdout.log").write_text(completed.stdout, encoding="utf-8")
    (workspace_path / "runner.stderr.log").write_text(completed.stderr, encoding="utf-8")
    coverage_dat = workspace_path / "coverage.dat"
    sim_log = workspace_path / "sim.log"
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "kind": "rtl_coverage",
        "generated_at": _utc_now(),
        "design_id": design,
        "command": command,
        "elapsed_seconds": round(elapsed, 2),
        "runner_returncode": completed.returncode,
        "workspace": str(workspace_path),
        "runner_stdout_tail": completed.stdout[-2000:],
        "runner_stderr_tail": completed.stderr[-2000:],
        "sim_log": str(sim_log),
        "coverage_dat": str(coverage_dat),
        "threshold_percent": threshold,
        "boundary": (
            "RTL coverage from Verilator 5.044 inside the locked LibreLane container; "
            "line + branch + expr(condition) combined is the V1 coverage threshold, "
            "toggle and FSM coverage are reported separately; not Python business coverage."
        ),
    }
    if completed.returncode != 0 or not coverage_dat.is_file() or not sim_log.is_file():
        report.update(
            status="fail",
            simulation_passed=False,
            reasons=["仿真/覆盖率采集失败，未生成 coverage.dat 或 sim.log"],
        )
    else:
        coverage = parse_verilator_coverage(
            coverage_dat.read_text(encoding="utf-8", errors="replace")
        )
        sim_text = sim_log.read_text(encoding="utf-8", errors="replace")
        fsm = parse_fsm_output(sim_text, fsm_spec)
        line_cond = coverage.get("line_condition_percent")
        meets = line_cond is not None and float(line_cond) >= threshold
        simulation_passed = "SIM PASS errors=0" in sim_text and "SIM FAIL" not in sim_text
        reasons = []
        if not simulation_passed:
            reasons.append("RTL 仿真未通过（未找到 SIM PASS errors=0）")
        if line_cond is None:
            reasons.append("未解析到 RTL line/condition 覆盖率")
        elif float(line_cond) < threshold:
            reasons.append(
                f"RTL line/branch/condition 覆盖率 {line_cond}% 低于阈值 {threshold}%"
            )
        report.update(
            status="pass" if simulation_passed and meets else "not_passed",
            simulation_passed=simulation_passed,
            coverage=coverage,
            fsm_coverage=fsm,
            meets_threshold=meets,
            reasons=reasons,
        )
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_rtl_coverage")
    parser.add_argument("--design", default=DEFAULT_DESIGN)
    parser.add_argument("--workspace")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    args = parser.parse_args(argv)
    report = run_rtl_coverage(
        design=args.design,
        workspace=Path(args.workspace) if args.workspace else None,
        output=Path(args.output),
        threshold=args.threshold,
    )
    summary = {
        key: report.get(key)
        for key in (
            "kind",
            "design_id",
            "status",
            "simulation_passed",
            "meets_threshold",
            "threshold_percent",
            "reasons",
        )
    }
    summary["coverage"] = report.get("coverage")
    summary["fsm_coverage"] = report.get("fsm_coverage")
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
