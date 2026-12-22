"""M4 community-stage evidence aggregator (honest, never aggregates to green)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_DIR = ROOT / "evidence/m4"


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _read(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def evaluate_v10(*, profile: dict[str, Any] | None) -> dict[str, Any]:
    calibration = None
    if profile and profile.get("design_id") == "spm":
        calibration = {
            "status": "calibrated" if profile.get("calibrated") is True else "not_calibrated",
            "n_runs": profile.get("n_runs"),
            "pdk_id": profile.get("pdk_id"),
            "profile_path": "evidence/m4/noise-profile-spm-sky130a.json",
            "reason": profile.get("reason"),
        }
    return {
        "schema_version": "1.0",
        "kind": "v10_community_challenge",
        "generated_at": _utc_now(),
        "external_contributors": {
            "required": 3,
            "obtained": 0,
            "status": "not_obtained",
            "reason": (
                "未获得 + 原因：无 ≥3 名外部贡献者按 osw reproduce 复算记录"
                "（当前无 git remote 与外部社区渠道，未编造贡献者/结果）"
            ),
        },
        "second_demo_calibration": calibration
        or {
            "status": "not_obtained",
            "reason": "未获得 + 原因：第二 demo spm NoiseProfile 尚未生成",
        },
        "status": "not_obtained",
        "note": "V10 为 M4 社区化目标，不阻断 v1.0；第二 demo T 标定见 second_demo_calibration",
    }


def run_m4_evidence(output_dir: Path = EVIDENCE_DIR) -> dict[str, Any]:
    output_dir = Path(output_dir)
    spm_report = _read(output_dir / "spm-3pdk.json")
    profile = _read(output_dir / "noise-profile-spm-sky130a.json")
    calibration = _read(output_dir / "spm-noise-calibration.json")
    v10 = evaluate_v10(profile=profile)
    _write(output_dir / "v10-community.json", v10)
    demo_day = {
        "schema_version": "1.0",
        "kind": "demo_day",
        "generated_at": _utc_now(),
        "materials": "docs/community/demo-day.md",
        "feedback_ledger": "docs/community/feedback-ledger.md",
        "commands": [
            "python -m ci.run_m4_evidence",
            "python -m ci.run_spm_3pdk --threads 2",
            "python -m osw.cli reproduce m0-pass-r1 --pdk-root pdk --threads 4",
        ],
        "evidence_artifacts": [
            _rel(path)
            for path in (
                output_dir / "spm-3pdk.json",
                output_dir / "noise-profile-spm-sky130a.json",
                output_dir / "spm-noise-calibration.json",
                ROOT / "evidence/m3/e2e-report.json",
                ROOT / "evidence/m3/evidence.json",
            )
            if path.is_file()
        ],
        "screenshots": {
            "status": "not_obtained",
            "reason": "未获得 + 原因：社区演示日尚未实际举行，未采集截图；不伪造截图路径",
        },
        "external_feedback": {
            "obtained": 0,
            "status": "not_obtained",
            "reason": "未获得 + 原因：无外部试用者/贡献者记录（无 git remote 与社区渠道）",
        },
    }
    _write(output_dir / "demo-day.json", demo_day)
    checks = {
        "v9_spm_3pdk": {
            "present": spm_report is not None,
            "status": (spm_report or {}).get("status", "not_obtained"),
            "summary": (spm_report or {}).get("summary"),
        },
        "v10_community": {
            "present": True,
            "status": v10["status"],
            "second_demo_calibration": v10["second_demo_calibration"],
        },
        "wasm_layout_prototype": {
            "present": (ROOT / "web/frontend/src/wasmLayoutAdapter.ts").is_file(),
            "experimental": True,
            "authoritative": False,
            "pixel_persistence": False,
            "browser_runtime_status": "not_obtained",
            "browser_runtime_reason": "未获得 + 原因：未在真实浏览器环境运行 WASM 原型（仅 TypeScript 原型与构建检查）",
        },
        "rfc_and_templates": {
            "rfcs": [
                path.relative_to(ROOT).as_posix()
                for path in sorted((ROOT / "docs/rfcs").glob("*.md"))
            ],
            "templates": [
                path.relative_to(ROOT).as_posix()
                for path in sorted(
                    list((ROOT / "docs/contribution-templates").glob("*.md"))
                    + [ROOT / ".github/PULL_REQUEST_TEMPLATE.md"]
                )
                if path.is_file()
            ],
        },
        "multilingual_docs": {
            "chinese_authoritative": ["README.md", "CONTRIBUTING.md"],
            "english_translations": [
                path for path in ("README.en.md", "CONTRIBUTING.en.md")
                if (ROOT / path).is_file()
            ],
        },
        "community_demo": {
            "materials": "docs/community/demo-day.md",
            "materials_present": (ROOT / "docs/community/demo-day.md").is_file(),
            "feedback_ledger": "docs/community/feedback-ledger.md",
            "demo_day_evidence": _rel(output_dir / "demo-day.json"),
            "screenshots_status": "not_obtained",
            "screenshots_reason": "未获得 + 原因：社区演示日尚未实际举行，未采集截图",
        },
    }
    report = {
        "schema_version": "1.0",
        "kind": "m4_evidence",
        "generated_at": _utc_now(),
        "command": "python -m ci.run_m4_evidence",
        "all_green": False,
        "boundary": (
            "M4 社区化证据：V9 spm×3PDK 缺 GF180MCU 与 spm T 配对能力（GF180 未获得 + 原因）、"
            "V10 缺外部贡献者复算（未获得 + 原因）；不聚合为全绿、不阻断 v1.0"
        ),
        "checks": checks,
        "artifacts": [
            _rel(path)
            for path in (
                output_dir / "spm-3pdk.json",
                output_dir / "noise-profile-spm-sky130a.json",
                output_dir / "spm-noise-calibration.json",
                output_dir / "v10-community.json",
                output_dir / "demo-day.json",
            )
            if path.is_file()
        ],
        "spm_noise_calibration": calibration,
    }
    _write(output_dir / "evidence.json", report)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_m4_evidence")
    parser.add_argument("--output-dir", default=str(EVIDENCE_DIR))
    args = parser.parse_args(argv)
    report = run_m4_evidence(Path(args.output_dir))
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
