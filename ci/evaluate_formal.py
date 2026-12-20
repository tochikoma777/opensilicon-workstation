"""kepler-formal L1 evaluation probe (report only; not M0/M1 hard acceptance)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
from typing import Any, Sequence


def _command_line() -> str:
    argv = list(getattr(sys, "orig_argv", []))
    if argv:
        return shlex.join(argv)
    return shlex.join(["python", *sys.argv])


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _probe_command(name: str) -> dict[str, Any]:
    path = shutil.which(name)
    if not path:
        return {
            "name": name,
            "found": False,
            "path": None,
            "command": None,
            "returncode": None,
            "stdout": "",
            "stderr": "",
            "status": "not_installed",
        }
    command = [path, "--version"]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return {
            "name": name,
            "found": True,
            "path": path,
            "command": shlex.join(command),
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "status": "executed",
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "name": name,
            "found": True,
            "path": path,
            "command": shlex.join(command),
            "returncode": None,
            "stdout": "",
            "stderr": str(exc),
            "status": "probe_failed",
        }


def run_evaluation(output: Path | str) -> dict[str, Any]:
    tools = ["kepler-formal", "sby", "yosys"]
    probes = [_probe_command(name) for name in tools]
    python_modules = {
        name: bool(importlib.util.find_spec(name))
        for name in ("kepler_formal", "keplerform")
    }
    kepler = probes[0]
    adopted = False
    if not kepler["found"]:
        decision_reason = (
            "未获得 + 原因：本地环境未安装 kepler-formal（which kepler-formal 为空）；"
            "不采用当前外部工具作为 M0/M1 主链路或硬验收项（决策台账 D9）；"
            "如后续 M2 评估，需固定不可变版本并补许可证/来源记录。"
        )
    else:
        decision_reason = (
            "kepler-formal 可执行文件存在，但 M1 范围仅评估报告，不接入 M0/M1 硬验收；"
            "需在固定版本与真实样例上复测后再决定是否采用。"
        )
    report = {
        "schema_version": "1.0",
        "kind": "kepler_formal_l1_evaluation",
        "generated_at": _utc_now(),
        "command": _command_line(),
        "python": platform.python_version(),
        "tools_probed": probes,
        "python_modules": python_modules,
        "decision": "adopted" if adopted else "not_adopted",
        "decision_reason": decision_reason,
        "hard_acceptance": False,
        "m0_m1_gate_impact": "none",
        "boundary": (
            "本报告仅记录真实环境探测结果与采用/不采用理由；"
            "kepler-formal 不进入 M0/M1 硬验收，不改变现有 M0 全套测试与 V1~V8 口径。"
        ),
    }
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.evaluate_formal")
    parser.add_argument(
        "--output", default="evidence/m1/kepler-formal-eval.json"
    )
    args = parser.parse_args(argv)
    report = run_evaluation(Path(args.output))
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
