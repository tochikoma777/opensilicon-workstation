"""Docker compose / offline deployment smoke checks (honest about availability)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import time
import urllib.request
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = ROOT / "deploy" / "docker-compose.yml"


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def run_compose_smoke(
    *,
    compose_file: Path = COMPOSE_FILE,
    execute_up: bool = False,
    timeout_seconds: int = 60,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "kind": "compose_smoke",
        "generated_at": _utc_now(),
        "compose_file": compose_file.as_posix(),
        "docker_cli_present": shutil.which("docker") is not None,
        "checks": [],
        "status": "fail",
    }
    if not compose_file.is_file():
        report["reason"] = f"compose file missing: {compose_file}"
        return report
    text = compose_file.read_text(encoding="utf-8")
    report["checks"].append(
        {
            "name": "locked_worker_image_digest",
            "ok": "ghcr.io/librelane/librelane@sha256:" in text,
        }
    )
    report["checks"].append(
        {
            "name": "no_manual_build_required",
            "ok": "build:" in text and "dockerfile: deploy/Dockerfile" in text,
        }
    )
    if not report["docker_cli_present"]:
        report["status"] = "unavailable"
        report["reason"] = "未获得 + 原因：docker CLI 不可用"
        return report
    config = subprocess.run(
        ["docker", "compose", "-f", str(compose_file), "config"],
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    report["compose_config_returncode"] = config.returncode
    report["checks"].append(
        {"name": "compose_config_valid", "ok": config.returncode == 0}
    )
    if config.returncode != 0:
        report["reason"] = config.stderr.strip() or "docker compose config failed"
        return report
    dockerfile = (ROOT / "deploy/Dockerfile").read_text(encoding="utf-8") if (ROOT / "deploy/Dockerfile").is_file() else ""
    import re

    digests = re.findall(r"@sha256:[0-9a-f]{64}", dockerfile)
    report["base_image_pin"] = {
        "locked": len(digests) >= 2,
        "pinned_digests": sorted(set(digests)),
        "boundary": (
            "应用镜像基础 python/node 均使用固定 @sha256 digest；worker 使用锁定 LibreLane digest"
            if len(digests) >= 2
            else "未获得 + 原因：基础镜像 digest 未全部固定"
        ),
    }
    if execute_up:
        up = subprocess.run(
            ["docker", "compose", "-f", str(compose_file), "up", "-d", "osw"],
            capture_output=True,
            text=True,
            timeout=timeout_seconds * 10,
            check=False,
        )
        report["compose_up_returncode"] = up.returncode
        report["checks"].append({"name": "compose_up", "ok": up.returncode == 0})
        health_ok = False
        health_url = "http://127.0.0.1:8000/health"
        for _ in range(30):
            try:
                with urllib.request.urlopen(health_url, timeout=2.0) as response:
                    health_ok = response.status == 200
                    if health_ok:
                        report["health_body"] = response.read().decode("utf-8", "replace")
                        break
            except Exception:
                time.sleep(0.5)
        report["checks"].append({"name": "compose_up_health_200", "ok": health_ok})
        report["status"] = "pass" if up.returncode == 0 and health_ok else "fail"
        if report["status"] != "pass":
            report["reason"] = (
                (up.stderr or up.stdout).strip()[-2000:] or "compose up/health check failed"
            )
        else:
            report["reason"] = "docker compose up -d osw succeeded and /health returned 200"
    else:
        report["status"] = "pass"
        report["reason"] = "compose config validated; compose up not executed in this smoke mode"
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.compose_smoke")
    parser.add_argument("--compose-file", default=str(COMPOSE_FILE))
    parser.add_argument("--execute-up", action="store_true")
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    report = run_compose_smoke(
        compose_file=Path(args.compose_file), execute_up=args.execute_up
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        print(rendered)
    return 0 if report["status"] in ("pass", "unavailable") else 1


if __name__ == "__main__":
    raise SystemExit(main())
