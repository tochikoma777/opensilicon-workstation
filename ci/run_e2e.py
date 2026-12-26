"""Playwright E2E runner: starts the real backend and runs E2E-1~10."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any, Sequence
import urllib.request

from orchestrator import EventStore

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "web/frontend"
E2E_DIR = FRONTEND / "e2e"
DEFAULT_PORT = 8011
EXPECTED_E2E = [f"E2E-{index}" for index in range(1, 11)]
EXPECTED_US = [f"US-{index}" for index in range(1, 9)]
EXTRA_E2E = ["E2E-US1"]
PASS_MARKER = re.compile(r"[✓✔]\s+\d+\s+\[[^\]]+\]\s+›")


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _playwright_passed_titles(stdout: str) -> list[str]:
    """Extract passed test titles from Playwright's default line reporter output."""
    titles: list[str] = []
    for line in stdout.splitlines():
        if not PASS_MARKER.search(line):
            continue
        title = line.split("›")[-1].strip()
        title = re.sub(r"\s+\([^()]*\)\s*$", "", title).strip()
        if title:
            titles.append(title)
    return titles


def _scenario_ids(titles: Sequence[str], expected: Sequence[str]) -> list[str]:
    text = "\n".join(titles)
    found = []
    for scenario in expected:
        pattern = rf"(?<![A-Za-z0-9]){re.escape(scenario)}(?![0-9])"
        if re.search(pattern, text):
            found.append(scenario)
    return found


def _find_node() -> tuple[str | None, str]:
    candidates: list[Path] = []
    if os.environ.get("OSW_NODE_BIN"):
        candidates.append(Path(os.environ["OSW_NODE_BIN"]))
    local = Path("/tmp/osw-node20/bin/node")
    if local.is_file():
        candidates.append(local)
    which = shutil.which("node")
    if which:
        candidates.append(Path(which))
    for candidate in candidates:
        if not candidate.is_file():
            continue
        probe = subprocess.run(
            [str(candidate), "-p", "process.versions.node"],
            capture_output=True,
            text=True,
            check=False,
        )
        version = probe.stdout.strip()
        if probe.returncode != 0 or not version:
            continue
        major = int(version.split(".", 1)[0])
        if major >= 20:
            return str(candidate), version
    return None, "未找到 Node.js >=20（Playwright 1.65 要求）"


def _library_env() -> tuple[dict[str, str], str]:
    env: dict[str, str] = {}
    local_roots = [
        Path(os.environ.get("OSW_PW_LIBS", "")),
        Path("/tmp/osw-pw-libs/root/usr/lib/x86_64-linux-gnu"),
    ]
    extra = [str(path) for path in local_roots if str(path) not in ("", ".") and path.is_dir()]
    current = os.environ.get("LD_LIBRARY_PATH", "")
    if extra:
        env["LD_LIBRARY_PATH"] = ":".join(extra + ([current] if current else []))
    return env, ":".join(extra)


def _browser_library_status(env: dict[str, str]) -> tuple[bool, str]:
    cache = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", Path.home() / ".cache/ms-playwright"))
    shells = sorted(cache.glob("chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell"))
    if not shells:
        return False, "未获得 + 原因：未找到 Playwright chromium headless shell 缓存"
    shell = shells[-1]
    ldd = subprocess.run(
        ["ldd", str(shell)],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **env},
    )
    missing = sorted(
        {
            line.split("=>")[0].strip()
            for line in ldd.stdout.splitlines()
            if "not found" in line
        }
    )
    if missing:
        return False, f"未获得 + 原因：Chromium 缺少系统共享库 {missing}（可执行 install-deps 或设置 OSW_PW_LIBS）"
    return True, ""


def _wait_health(port: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.2)
    return False


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0


def _seed_ui_us7_fixture(database: Path, workspace_dir: Path) -> None:
    """Seed a UI fixture run with a rejected tool-call event for US-7 display test.

    This is demo fixture data for AgentView rendering; real sandbox/tool-boundary
    behavior remains covered by tests/test_sandbox_v6.py.
    """
    from datetime import datetime, timezone

    from orchestrator.contracts import create_event
    from web.backend.execution import create_ui_run, start_ui_run

    run_id = "ui-us7-agent"
    create_ui_run(
        {"run_id": run_id, "requirement": "UART 115200 APB 50MHz"},
        db_path=database,
        workspace_root=workspace_dir,
    )
    start_ui_run(run_id, db_path=database)
    with EventStore(database) as store:
        seq = store.latest_seq(run_id) + 1
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        store.append_event(
            create_event(
                event_id="evt-ui-us7-tool-rejected",
                run_id=run_id,
                run_seq=seq,
                node_id="S0",
                ts=timestamp,
                actor="agent",
                event_type="ToolCalled",
                payload={
                    "invocation_id": "inv-ui-us7-fixture",
                    "stage": "S0",
                    "agent": "SpecReview",
                    "tool_call": {
                        "tool": "shell",
                        "path": "/etc/passwd",
                        "reason": "ui fixture boundary probe",
                    },
                    "result": {
                        "allowed": False,
                        "code": "TOOL_BOUNDARY_DENIED",
                        "reason": "path outside workspace allowlist",
                    },
                },
                trace_id=f"trace-{run_id}",
            )
        )


def run_e2e(*, output: Path | None = None, port: int = DEFAULT_PORT) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "kind": "e2e",
        "generated_at": _utc_now(),
        "scenarios": [f"E2E-{index}" for index in range(1, 11)],
        "us_scenarios": [f"US-{index}" for index in range(1, 9)],
        "boundary": "Playwright + 真实后端 + 构建后前端；不靠隐藏后门",
    }
    if not (E2E_DIR / "e2e-1-10.spec.ts").is_file():
        report.update(
            status="not_obtained",
            reason="未获得 + 原因：缺少 web/e2e/e2e-1-10.spec.ts",
        )
        return report
    if not (FRONTEND / "node_modules/@playwright/test").is_dir():
        report.update(
            status="not_obtained",
            reason="未获得 + 原因：@playwright/test 未安装（需 npm ci 锁定依赖）",
        )
        return report
    if not (FRONTEND / "dist/index.html").is_file():
        report.update(
            status="not_obtained",
            reason="未获得 + 原因：web/frontend/dist 未构建（需 npm run build）",
        )
        return report
    node_bin, node_detail = _find_node()
    if node_bin is None:
        report.update(status="not_obtained", reason=f"未获得 + 原因：{node_detail}")
        return report
    report["node"] = node_detail
    lib_env, lib_path = _library_env()
    browser_ok, browser_reason = _browser_library_status(lib_env)
    if not browser_ok:
        report.update(status="not_obtained", reason=browser_reason)
        return report
    if lib_path:
        report["ld_library_path"] = lib_path

    seed_database = ROOT / "runs/m2/events.sqlite3"
    if not seed_database.is_file():
        report.update(
            status="not_obtained",
            reason="未获得 + 原因：缺少 runs/m2/events.sqlite3（需先运行 ci.run_m2_evidence）",
        )
        return report
    if not _port_free(port):
        report.update(
            status="not_obtained",
            reason=f"未获得 + 原因：端口 {port} 已被占用，无法启动真实后端",
        )
        return report
    temp_dir = Path(tempfile.mkdtemp(prefix="osw-e2e-"))
    database = temp_dir / "events.sqlite3"
    shutil.copy2(seed_database, database)
    evidence_dir = temp_dir / "evidence-exports"
    workspace_dir = temp_dir / "ui-runs"
    metrics_path = temp_dir / "browser-metrics.json"
    _seed_ui_us7_fixture(database, workspace_dir)
    server_env = {
        **os.environ,
        "OSW_EVENTS_DB": database.as_posix(),
        "OSW_EVIDENCE_DIR": evidence_dir.as_posix(),
        "OSW_UI_WORKSPACE": workspace_dir.as_posix(),
    }
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "web.backend.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        env=server_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        if not _wait_health(port):
            server_output = ""
            if server.poll() is not None:
                server_output = (server.stdout.read() if server.stdout else "")[-1000:]
            report.update(
                status="fail",
                reason=f"真实后端未在端口 {port} 就绪: {server_output}",
            )
            return report
        node_dir = str(Path(node_bin).parent)
        env = {
            **os.environ,
            **lib_env,
            "PATH": node_dir + os.pathsep + os.environ.get("PATH", ""),
            "OSW_E2E_BASE_URL": f"http://127.0.0.1:{port}",
            "OSW_E2E_RUN_ID": os.environ.get("OSW_E2E_RUN_ID", "m2-evidence-001"),
            "OSW_E2E_METRICS": metrics_path.as_posix(),
            "OSW_E2E_UI_DIR": workspace_dir.as_posix(),
        }
        completed = subprocess.run(
            [
                node_bin,
                str(FRONTEND / "node_modules/@playwright/test/cli.js"),
                "test",
                "-c",
                str(E2E_DIR / "playwright.config.ts"),
            ],
            cwd=FRONTEND,
            capture_output=True,
            text=True,
            timeout=420,
            check=False,
            env=env,
        )
        report["returncode"] = completed.returncode
        report["stdout_tail"] = completed.stdout[-3000:]
        report["stderr_tail"] = completed.stderr[-1500:]
        passed_titles = _playwright_passed_titles(completed.stdout or "")
        e2e_run = _scenario_ids(passed_titles, EXPECTED_E2E)
        us_run = _scenario_ids(passed_titles, EXPECTED_US)
        extra_run = _scenario_ids(passed_titles, EXTRA_E2E)
        missing_e2e = [item for item in EXPECTED_E2E + EXTRA_E2E if item not in e2e_run + extra_run]
        missing_us = [item for item in EXPECTED_US if item not in us_run]
        report["scenarios"] = e2e_run
        report["extra_scenarios"] = extra_run
        report["us_scenarios_run"] = us_run
        report["us_scenarios_not_run"] = missing_us
        report["scenario_count"] = len(passed_titles)
        report["missing_scenarios"] = missing_e2e + missing_us
        report["status"] = (
            "pass"
            if completed.returncode == 0 and not missing_e2e and not missing_us
            else "fail"
        )
        report["boundary"] = (
            "Playwright + 真实后端 + 构建后前端；不靠隐藏后门；"
            "US-1 走真实 UI 路径，阶段执行使用显式标注 ui-fixture（非 EDA/LLM 签核）；"
            "US-2~US-8 覆盖 UI 关键路径与既有投影/测试边界"
        )
        if metrics_path.is_file():
            try:
                report["browser_metrics"] = json.loads(metrics_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                report["browser_metrics"] = None
        if completed.returncode != 0:
            report["reason"] = "Playwright E2E 用例失败"
        elif report["status"] != "pass":
            report["reason"] = (
                "Playwright 返回 0 但缺少预期场景："
                + ", ".join(missing_e2e + missing_us)
            )
        return report
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        shutil.rmtree(temp_dir, ignore_errors=True)



def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_e2e")
    parser.add_argument("--output", default="evidence/m3/e2e-report.json")
    args = parser.parse_args(argv)
    report = run_e2e()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if report.get("browser_metrics"):
        (output.parent / "ui-browser-metrics.json").write_text(
            json.dumps(report["browser_metrics"], ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["status"] in ("pass", "not_obtained") else 1


if __name__ == "__main__":
    raise SystemExit(main())
