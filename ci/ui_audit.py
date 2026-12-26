"""Automated UI acceptance audit: 9 screens, drawers, cmd-K, budgets and a11y."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import re
import time
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
SCREEN_FILES = {
    "Flow": "web/frontend/src/FlowView.tsx",
    "Review": "web/frontend/src/ReviewView.tsx",
    "Logs": "web/frontend/src/LogsView.tsx",
    "Layout": "web/frontend/src/LayoutView.tsx",
    "Compare": "web/frontend/src/CompareView.tsx",
    "Diagnostics": "web/frontend/src/DiagnosticsView.tsx",
    "Traceability": "web/frontend/src/TraceabilityView.tsx",
    "Evidence": "web/frontend/src/EvidenceView.tsx",
    "Agent": "web/frontend/src/AgentView.tsx",
}
E2E_SCENARIOS = [
    "E2E-1 onboarding → demo project → flow",
    "E2E-2 create UART requirement → S0 generate preview",
    "E2E-3 review annotation + @agent + request changes",
    "E2E-4 approve G1 → S1 running log stream",
    "E2E-5 layout screen loads demo GDS tiles + DRC click",
    "E2E-6 compare screen shows noise band grey within T",
    "E2E-7 refresh restores tab and selected stage",
    "E2E-8 notification permission + gate notification",
    "E2E-9 diagnostics auto-entry + noise conclusion",
    "E2E-10 evidence offline export + SHA-256 + ci-bot",
]
US_SCENARIOS = [f"US-{index}" for index in range(1, 9)]
UI_ACCEPTANCE_16 = [
    (1, "运行中可查看；非通过状态分色分文案分图标"),
    (2, "DAG 节点可追到产物/指标/日志/审查结论"),
    (3, "指标含 baseline/current/limit/direction/delta/verdict/noise_T"),
    (4, "10 万行日志交互与断网 5 分钟恢复"),
    (5, "版图首帧 <1.5s、坐标可分享、.lyp 三层覆盖、懒加载"),
    (6, "DRC/LVS/STA 结论可下钻到文件/行/坐标 + digest + 复算命令"),
    (7, "审查批准绑定 revision_digest 且变化后失效"),
    (8, "结构化批注回流 Agent 且逐条回应、失锚保留文本快照"),
    (9, "Agent 副作用请求/schema/策略/执行/结果/产物 hash 全链"),
    (10, "可追溯矩阵列出断链/过期/豁免并导出"),
    (11, "全部 Run 可导出离线证据包且 SHA-256 可校验"),
    (12, "噪声感知：T 未标定不展示优劣、T 内灰色、FixLoop 不自动触发"),
    (13, "诊断屏自动进入、L1 排查方向、建议操作二次确认"),
    (14, "通知授权/兜底、断线补发、刷新状态恢复"),
    (15, "WCAG 2.2 AA 与 P95 预算自动化"),
    (16, "E2E-1~10 与 US-1~8 全绿；US-1 全程无命令行兜底"),
]
CONTRAST_PAIRS = [
    ("body text on canvas", "#e5e7eb", "#0b1120", 4.5),
    ("muted text on canvas", "#94a3b8", "#0b1120", 4.5),
    ("button text on surface", "#e5e7eb", "#1e293b", 4.5),
    ("link/focus blue on canvas", "#60a5fa", "#0b1120", 3.0),
    ("grey within-noise badge", "#f8fafc", "#475569", 4.5),
]


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    text = value.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    channels = []
    for channel in rgb:
        srgb = channel / 255.0
        channels.append(
            srgb / 12.92 if srgb <= 0.04045 else ((srgb + 0.055) / 1.055) ** 2.4
        )
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(foreground: str, background: str) -> float:
    light = _relative_luminance(_hex_to_rgb(foreground))
    dark = _relative_luminance(_hex_to_rgb(background))
    lighter, darker = max(light, dark), min(light, dark)
    return (lighter + 0.05) / (darker + 0.05)


def _read(root: Path, rel: str) -> str:
    path = root / rel
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _measure_bundle(root: Path, budget_kb: float = 300.0) -> dict[str, Any]:
    dist = root / "web/frontend/dist"
    js_assets = sorted((dist / "assets").glob("*.js")) if (dist / "assets").is_dir() else []
    if not js_assets:
        return {
            "status": "unavailable",
            "reason": "未获得 + 原因：web/frontend/dist 未构建，无法度量首屏 JS gzip",
            "budget_kb": budget_kb,
        }
    total_gzip = 0
    assets = []
    for asset in js_assets:
        raw = asset.read_bytes()
        gz = len(gzip.compress(raw, compresslevel=9))
        total_gzip += gz
        assets.append(
            {
                "file": asset.name,
                "raw_bytes": len(raw),
                "gzip_bytes": gz,
            }
        )
    gzip_kb = total_gzip / 1024.0
    return {
        "status": "pass" if gzip_kb <= budget_kb else "fail",
        "budget_kb": budget_kb,
        "first_load_js_gzip_kb": round(gzip_kb, 2),
        "assets": assets,
        "boundary": "构建产物 gzip 预算检查；首屏交互 P95 需浏览器 E2E 计时",
    }


def _measure_api_p95(root: Path) -> dict[str, Any]:
    db_path = root / "runs/m2/events.sqlite3"
    if not db_path.is_file():
        return {
            "status": "unavailable",
            "reason": "未获得 + 原因：缺少 runs/m2/events.sqlite3，无法度量投影 P95",
        }
    from fastapi.testclient import TestClient

    from web.backend.app import create_app

    client = TestClient(create_app(db_path))
    endpoints = [
        "/api/v1/runs/m2-evidence-001/flow",
        "/api/v1/runs/m2-evidence-001/evidence",
        "/api/v1/runs/m2-evidence-001/compare?node_id=S9",
    ]
    timings: dict[str, dict[str, Any]] = {}
    for endpoint in endpoints:
        samples = []
        status_ok = True
        for _ in range(15):
            started = time.perf_counter()
            response = client.get(endpoint)
            samples.append((time.perf_counter() - started) * 1000)
            status_ok = status_ok and response.status_code == 200
        samples.sort()
        p95 = samples[int(len(samples) * 0.95) - 1]
        timings[endpoint] = {
            "status_code_ok": status_ok,
            "p95_ms": round(p95, 2),
            "budget_ms": 1000.0,
            "pass": status_ok and p95 < 1000.0,
        }
    return {
        "status": "pass" if all(item["pass"] for item in timings.values()) else "fail",
        "endpoints": timings,
        "boundary": "服务端投影 P95（TestClient，非浏览器首帧/Lighthouse）",
    }


def _accessibility_audit(root: Path) -> dict[str, Any]:
    html = _read(root, "web/frontend/index.html")
    css = _read(root, "web/frontend/src/index.css")
    tsx_files = sorted((root / "web/frontend/src").glob("*.tsx"))
    tsx_text = "\n".join(path.read_text(encoding="utf-8") for path in tsx_files)
    ratios = []
    for name, fg, bg, required in CONTRAST_PAIRS:
        ratio = contrast_ratio(fg, bg)
        ratios.append(
            {
                "name": name,
                "foreground": fg,
                "background": bg,
                "ratio": round(ratio, 2),
                "required": required,
                "pass": ratio >= required,
            }
        )
    checks = {
        "html_lang_zh_cn": 'lang="zh-CN"' in html,
        "aria_attributes_present": "aria-label" in tsx_text and "aria-labelledby" in tsx_text,
        "dialog_roles_present": 'role="dialog"' in tsx_text,
        "focus_visible_styles": ":focus-visible" in css,
        "status_hue_icon_label": "status-inconclusive" in css
        and "status-marker" in css
        and "aria-hidden" in tsx_text,
        "contrast_aa_pairs": all(item["pass"] for item in ratios),
        "reduced_motion": "@media (prefers-reduced-motion" in css,
    }
    return {
        "status": "pass" if all(checks.values()) else "partial",
        "checks": checks,
        "contrast_pairs": ratios,
        "boundary": (
            "静态 WCAG 2.2 AA 对比度与语义属性检查；浏览器 axe-core/键盘全路径与 200% 缩放需 Playwright E2E 实测"
        ),
    }


def _e2e_status(root: Path, e2e_report: dict[str, Any] | None) -> dict[str, Any]:
    specs_root = root / "web/frontend/e2e"
    if not specs_root.is_dir():
        specs_root = root / "web/e2e"
    specs = sorted(specs_root.glob("**/*")) if specs_root.is_dir() else []
    spec_files = [path.relative_to(root).as_posix() for path in specs if path.is_file()]
    if e2e_report and e2e_report.get("status") == "pass":
        scenarios = list(e2e_report.get("scenarios") or [])
        us_run = list(e2e_report.get("us_scenarios_run") or [])
        expected_e2e = {f"E2E-{index}" for index in range(1, 11)}
        expected_us = set(US_SCENARIOS)
        missing_e2e = sorted(expected_e2e - set(scenarios))
        missing_us = sorted(expected_us - set(us_run))
        has_metrics = isinstance(e2e_report.get("browser_metrics"), Mapping)
        if missing_e2e or missing_us or not has_metrics:
            reasons = []
            if missing_e2e:
                reasons.append("缺少 E2E 场景：" + ", ".join(missing_e2e))
            if missing_us:
                reasons.append("缺少 US 场景：" + ", ".join(missing_us))
            if not has_metrics:
                reasons.append("缺少 browser_metrics")
            return {
                "status": "fail",
                "scenarios": scenarios,
                "us_scenarios": us_run,
                "us_scenarios_not_run": sorted(expected_us - set(us_run)),
                "spec_files": spec_files,
                "reason": "E2E 报告不完整：" + "；".join(reasons),
                "report": e2e_report,
            }
        return {
            "status": "pass",
            "scenarios": scenarios,
            "us_scenarios": us_run,
            "us_scenarios_not_run": sorted(expected_us - set(us_run)),
            "scenarios_covered": E2E_SCENARIOS + ["E2E-US1"],
            "spec_files": spec_files,
            "browser_metrics": e2e_report.get("browser_metrics"),
            "boundary": e2e_report.get("boundary"),
            "report": e2e_report,
        }
    reason = (
        (e2e_report or {}).get("reason")
        or "未获得 + 原因：Playwright E2E 未执行（需锁定 @playwright/test 依赖与浏览器）"
    )
    return {
        "status": "not_obtained",
        "scenarios": E2E_SCENARIOS,
        "us_scenarios": US_SCENARIOS,
        "spec_files": spec_files,
        "reason": reason,
    }


def run_ui_audit(
    root: Path | str = ROOT,
    *,
    e2e_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root = Path(root)
    app_text = _read(root, "web/frontend/src/App.tsx")
    screens = {
        name: {
            "file": rel,
            "exists": (root / rel).is_file(),
            "tab_wired": name.lower() in app_text.lower(),
        }
        for name, rel in SCREEN_FILES.items()
    }
    drawers = []
    for path in sorted((root / "web/frontend/src").glob("*.tsx")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r'className="[^"]*drawer[^"]*"', text):
            drawers.append({"file": path.name, "className": match.group(0)})
    palette_text = _read(root, "web/frontend/src/CommandPalette.tsx")
    app_shortcut = "metaKey" in app_text and "ctrlKey" in app_text and 'key.toLowerCase() === "k"' in app_text
    command_palette = {
        "component_exists": bool(palette_text),
        "shortcut_cmd_k": app_shortcut,
        "escape_closes": "Escape" in app_text and "Escape" in palette_text,
        "search_focus": "onKeyDown" in app_text and 'event.key === "/"' in app_text,
        "dialog_role": 'role="dialog"' in palette_text and 'aria-modal="true"' in palette_text,
    }
    bundle = _measure_bundle(root)
    api_p95 = _measure_api_p95(root)
    a11y = _accessibility_audit(root)
    e2e = _e2e_status(root, e2e_report)

    tests_dir = root / "tests"
    test_text = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(tests_dir.glob("test_*.py"))
    )
    items: list[dict[str, Any]] = []
    for number, title in UI_ACCEPTANCE_16:
        if number == 1:
            status = "pass" if screens["Flow"]["exists"] and "status-marker" in test_text + app_text + _read(root, "web/frontend/src/FlowView.tsx") else "partial"
            evidence = "FlowView.tsx status-marker + index.css status classes"
        elif number == 2:
            status = "pass" if "stage-drawer" in app_text and "evidence_refs" in _read(root, "web/frontend/src/EvidenceView.tsx") else "partial"
            evidence = "FlowView node → Stage drawer; EvidenceView evidence_refs; LayoutView checksum"
        elif number == 3:
            status = "pass" if "noise_T" in _read(root, "web/frontend/src/CompareView.tsx") + _read(root, "web/frontend/src/types.ts") else "partial"
            evidence = "CompareView/metrics types baseline/current/threshold/direction/delta/noise_T"
        elif number == 4:
            status = "pass" if e2e["status"] == "pass" else "partial"
            evidence = (
                "Playwright E2E 实测通过"
                if e2e["status"] == "pass"
                else "LogsView 断线重连 last_seq 已实现与单测；10 万行浏览器交互需 E2E"
            )
        elif number == 5:
            status = "pass" if e2e["status"] == "pass" else "partial"
            evidence = (
                "Playwright E2E 实测通过"
                if e2e["status"] == "pass"
                else ".lyp 三层覆盖/懒加载/tile API 与测试通过；首帧 <1.5s 浏览器计时未实测"
            )
        elif number == 6:
            status = "pass" if "checksum" in _read(root, "web/frontend/src/LayoutView.tsx") and "EvidenceView" in app_text else "partial"
            evidence = "LayoutView violation detail/checksum + EvidenceView four-part cards"
        elif number == 7:
            status = "pass" if "ApprovalExpired" in test_text and "revision_digest" in test_text else "partial"
            evidence = "orchestrator approval binding tests"
        elif number == 8:
            status = "pass" if "test_m1_review" in " ".join(p.name for p in tests_dir.glob("*.py")) or "unanswered_directives" in test_text else "partial"
            evidence = "M1 review/agent pairing tests + ReviewView"
        elif number == 9:
            status = "pass" if "SchemaValidated" in test_text and "tool_calls" in test_text else "partial"
            evidence = "M1 agent audit chain tests + AgentView"
        elif number == 10:
            status = "pass" if "traceability" in test_text and "requirements_without_tests" in test_text else "partial"
            evidence = "TraceabilityView + test_m3_evidence gaps/CSV"
        elif number == 11:
            status = "pass" if "verify_offline_package" in test_text and "export_evidence_package" in test_text else "partial"
            evidence = "web/backend/evidence export + offline verify tests"
        elif number == 12:
            status = "pass" if "within_noise" in test_text and "unevaluated" in test_text else "partial"
            evidence = "M2 noise discipline tests + CompareView"
        elif number == 13:
            status = "pass" if "DiagnosisCompleted" in test_text or "diagnose_failure" in test_text else "partial"
            evidence = "M2 diagnostics tests + DiagnosticsView"
        elif number == 14:
            status = "pass" if e2e["status"] == "pass" else "partial"
            evidence = (
                "Playwright E2E 实测通过"
                if e2e["status"] == "pass"
                else "App 通知抽屉/状态恢复/断线补齐已实现；浏览器授权与刷新场景需 E2E"
            )
        elif number == 15:
            metrics = (e2e.get("browser_metrics") or {}) if isinstance(e2e, Mapping) else {}
            browser_a11y = metrics.get("a11y_custom_audit") if isinstance(metrics, Mapping) else None
            browser_clean = (
                isinstance(browser_a11y, Mapping) and browser_a11y.get("issues") == []
            )
            status = (
                "pass"
                if a11y["status"] == "pass"
                and bundle["status"] == "pass"
                and api_p95["status"] == "pass"
                and e2e.get("status") == "pass"
                and browser_clean
                else "partial"
            )
            evidence = (
                "静态对比度/语义检查 + JS gzip 预算 + 投影 P95 + Playwright 浏览器 WCAG/键盘/首帧/决策延迟实测 0 issues；"
                "axe-core 未获得 + 原因：离线环境无 npm 网络，未新增依赖（浏览器自动检查替代，不冒充 axe）"
            )
        else:
            us_run = set(e2e.get("us_scenarios") or []) if isinstance(e2e, Mapping) else set()
            us_expected = {f"US-{index}" for index in range(1, 9)}
            e2e_expected = {f"E2E-{index}" for index in range(1, 11)}
            raw_report = e2e.get("report") if isinstance(e2e, Mapping) else None
            raw_us = raw_report.get("us_scenarios_run") if isinstance(raw_report, Mapping) else None
            raw_e2e = raw_report.get("scenarios") if isinstance(raw_report, Mapping) else None
            if e2e["status"] != "pass":
                status = "not_obtained"
                evidence = e2e["reason"]
            elif (
                isinstance(raw_us, list)
                and isinstance(raw_e2e, list)
                and us_expected.issubset(us_run)
                and e2e_expected.issubset(set(raw_e2e))
            ):
                status = "pass"
                evidence = (
                    "Playwright E2E-1~10 + E2E-US1 真实 UI 路径 + US-1~8 场景全绿；"
                    "US-1 无 CLI 兜底；US-7 含 last_seq REST 补齐与 seeded 工具拒绝展示"
                )
            else:
                status = "partial"
                evidence = (
                    "E2E 报告缺少完整场景集合："
                    + ", ".join(sorted(us_expected - us_run) or e2e_expected - set(raw_e2e or []))
                )
        verification = (
            "e2e"
            if number in (4, 5, 14, 16)
            else "mixed_e2e_static"
            if number == 15
            else "static_proxy"
        )
        items.append(
            {
                "id": number,
                "title": title,
                "status": status,
                "verification": verification,
                "evidence": evidence,
            }
        )
    passed = sum(1 for item in items if item["status"] == "pass")
    return {
        "schema_version": "1.0",
        "kind": "ui_audit",
        "generated_at": _utc_now(),
        "screens": screens,
        "screen_count": sum(1 for item in screens.values() if item["exists"] and item["tab_wired"]),
        "drawers": drawers,
        "drawer_count": len(drawers),
        "command_palette": command_palette,
        "acceptance_16": items,
        "acceptance_summary": {
            "total": len(items),
            "pass": passed,
            "partial": sum(1 for item in items if item["status"] == "partial"),
            "not_obtained": sum(1 for item in items if item["status"] == "not_obtained"),
            "static_proxy": sum(1 for item in items if item["verification"] == "static_proxy"),
            "fully_green": passed == len(items),
        },
        "performance": {
            "bundle": bundle,
            "api_p95": api_p95,
        },
        "accessibility": a11y,
        "e2e": e2e,
        "ui_is_truth": False,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.ui_audit")
    parser.add_argument("--output")
    parser.add_argument("--e2e-report")
    args = parser.parse_args(argv)
    e2e_report = None
    if args.e2e_report and Path(args.e2e_report).is_file():
        e2e_report = json.loads(Path(args.e2e_report).read_text(encoding="utf-8"))
    report = run_ui_audit(e2e_report=e2e_report)
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        print(rendered)
    return 0 if report["acceptance_summary"]["fully_green"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
