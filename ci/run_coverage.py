"""Collect business line/branch coverage with the locked coverage tool.

Runs the test suite under ``coverage.py --branch`` and writes a machine-readable
report (``evidence/stage6/coverage.json`` by default). V1 consumes the combined
line/branch percentage instead of treating VCD toggle coverage as line/cond.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "evidence/stage6/coverage.json"
DEFAULT_THRESHOLD = 90.0
SOURCE_SCOPE = "orchestrator,adapters,agents,osw,ci,web"


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _rate(covered: int, total: int) -> float | None:
    if total <= 0:
        return None
    return round(covered / total * 100.0, 2)


def summarize_coverage(
    data: Mapping[str, Any], *, threshold: float = DEFAULT_THRESHOLD
) -> dict[str, Any]:
    totals = data.get("totals") or {}
    statements = int(totals.get("num_statements") or 0)
    covered_lines = int(totals.get("covered_lines") or 0)
    branches = int(totals.get("num_branches") or 0)
    covered_branches = int(totals.get("covered_branches") or 0)
    line_percent = _rate(covered_lines, statements)
    branch_percent = _rate(covered_branches, branches)
    combined_percent = _rate(covered_lines + covered_branches, statements + branches)
    meets_threshold = combined_percent is not None and combined_percent >= threshold
    return {
        "coverage_line_cond": {
            "line_percent": line_percent,
            "branch_percent": branch_percent,
            "combined_percent": combined_percent,
            "threshold_percent": threshold,
            "covered_lines": covered_lines,
            "total_lines": statements,
            "covered_branches": covered_branches,
            "total_branches": branches,
        },
        "meets_threshold": meets_threshold,
    }


def run_coverage(
    *,
    output: Path | str = DEFAULT_OUTPUT,
    threshold: float = DEFAULT_THRESHOLD,
    pytest_args: Sequence[str] = ("tests/", "-q"),
) -> dict[str, Any]:
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data_file = output_path.parent / ".coverage-data"
    raw_json = output_path.parent / "coverage-raw.json"
    for stale in (data_file, raw_json):
        if stale.exists():
            stale.unlink()
    command = [
        sys.executable,
        "-m",
        "coverage",
        "run",
        "--branch",
        f"--source={SOURCE_SCOPE}",
        "-m",
        "pytest",
        *pytest_args,
    ]
    env = dict(os.environ)
    env["COVERAGE_FILE"] = str(data_file)
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "kind": "line_cond_coverage",
        "generated_at": _utc_now(),
        "command": " ".join(command),
        "source_scope": SOURCE_SCOPE.split(","),
        "pytest_returncode": completed.returncode,
        "pytest_stdout_tail": completed.stdout[-2000:],
        "pytest_stderr_tail": completed.stderr[-1000:],
    }
    if completed.returncode != 0:
        report.update(
            status="fail",
            reason="pytest failed under coverage; no coverage conclusion",
            coverage_line_cond=None,
            meets_threshold=False,
        )
    else:
        json_completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "coverage",
                "json",
                "--pretty-print",
                "-o",
                str(raw_json),
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if json_completed.returncode != 0 or not raw_json.is_file():
            report.update(
                status="fail",
                reason=(
                    "coverage json export failed: "
                    + (json_completed.stderr or json_completed.stdout)[-500:]
                ),
                coverage_line_cond=None,
                meets_threshold=False,
            )
        else:
            data = json.loads(raw_json.read_text(encoding="utf-8"))
            summary = summarize_coverage(data, threshold=threshold)
            report.update(
                status="pass" if summary["meets_threshold"] else "below_threshold",
                coverage_line_cond=summary["coverage_line_cond"],
                meets_threshold=summary["meets_threshold"],
                reason=(
                    "业务 line/branch 覆盖率已实测"
                    if summary["meets_threshold"]
                    else f"业务 line/branch 覆盖率低于阈值 {threshold}%"
                ),
                boundary=(
                    "business Python line+branch coverage from pytest via coverage.py; "
                    "not RTL line/condition signoff coverage, not VCD toggle coverage"
                ),
            )
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_coverage")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument("pytest_args", nargs="*", default=["tests/", "-q"])
    args = parser.parse_args(argv)
    report = run_coverage(
        output=args.output,
        threshold=args.threshold,
        pytest_args=args.pytest_args or ["tests/", "-q"],
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["status"] in ("pass", "below_threshold") else 1


if __name__ == "__main__":
    raise SystemExit(main())
