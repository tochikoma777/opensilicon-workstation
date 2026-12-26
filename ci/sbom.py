"""SBOM and license compliance matrix generator.

E3 assertions are never promoted into deterministic SBOM fields. The four
kinds of "free" are declared separately; copyleft source offers are verified
against deploy/copyleft_sources.yaml.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

import yaml

from ci.license_check import DEFAULT_NODE_MODULES, DEFAULT_WHITELIST, collect_node, run_license_check

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOCK = ROOT / "requirements.lock.txt"
DEFAULT_COPYLEFT = ROOT / "deploy" / "copyleft_sources.yaml"
DEFAULT_SBOM_OUTPUT = ROOT / "evidence" / "m3" / "sbom.json"
DEFAULT_MATRIX_OUTPUT = ROOT / "evidence" / "m3" / "compliance-matrix.json"
E3_BOUNDARY = (
    "E3 级许可/成熟度断言标注待核实，不进入 SBOM 确定字段与验收硬指标"
)
FOUR_FREES = {
    "toolchain_and_dependencies": "零费用、零 NDA、开源许可（M 级依赖须满足准入）",
    "pdk": "免费获取（SKY130A/GF180MCU/IHP-Open-PDK 均为 Apache-2.0；PDK 不重分发）",
    "llm": "本地开源权重 + vLLM/Ollama 为零费用零外联；用户自选商业 API 自行承担费用",
    "tapeout_channel": "不是免费：存在公开低成本流片通道，需用户自行核对面积下限、批次截止与商业条款",
}


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def parse_requirements_lock(path: Path = DEFAULT_LOCK) -> list[dict[str, str]]:
    components: list[dict[str, str]] = []
    if not path.is_file():
        return components
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = re.match(r"^([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?==([A-Za-z0-9_.+-]+)$", line)
        if match:
            components.append({"name": match.group(1), "version": match.group(2)})
    return components


def _python_licenses(whitelist_path: Path) -> dict[str, str]:
    report = run_license_check(whitelist_path)
    return {
        item["package"]: item.get("license", "UNKNOWN")
        for item in report.get("violations", [])
        if item.get("kind") == "python_license"
    }


def build_sbom(
    *,
    whitelist_path: Path = DEFAULT_WHITELIST,
    lock_path: Path = DEFAULT_LOCK,
    copyleft_path: Path = DEFAULT_COPYLEFT,
    node_modules: Path = DEFAULT_NODE_MODULES,
    generated_at: str | None = None,
) -> dict[str, Any]:
    whitelist = yaml.safe_load(Path(whitelist_path).read_text(encoding="utf-8"))
    python_versions = {item["name"]: item["version"] for item in parse_requirements_lock(lock_path)}
    license_report = run_license_check(whitelist_path)
    violations_by_python = {
        item["package"]: item.get("license")
        for item in license_report.get("violations", [])
        if item.get("kind") == "python_license"
    }
    components: list[dict[str, Any]] = []
    for name, version in sorted(python_versions.items()):
        components.append(
            {
                "type": "python",
                "name": name,
                "version": version,
                "license": whitelist.get("license_overrides", {}).get(name)
                or violations_by_python.get(name)
                or "see-license-check",
                "scope": "runtime-or-test",
                "verification": "locked requirements.lock.txt",
            }
        )
    node_found = collect_node(Path(node_modules))
    for key, info in sorted(node_found.items()):
        components.append(
            {
                "type": "node",
                "name": info["name"],
                "version": info["version"],
                "license": info["license"],
                "scope": "build-or-ui",
                "verification": "installed package.json + license-check",
            }
        )
    eda = whitelist.get("eda") or {}
    for name, entry in sorted(eda.items()):
        if not isinstance(entry, Mapping):
            continue
        components.append(
            {
                "type": "eda",
                "name": name,
                "version": entry.get("version") or entry.get("commit") or "image-locked-tool",
                "license": entry.get("license", "UNKNOWN"),
                "scope": "eda-runtime",
                "verification": "ci/license_whitelist.yaml + LibreLane tool_versions.txt",
            }
        )
    copyleft = yaml.safe_load(Path(copyleft_path).read_text(encoding="utf-8"))
    for name, entry in sorted((copyleft.get("components") or {}).items()):
        if not isinstance(entry, Mapping):
            continue
        components.append(
            {
                "type": "eda-copyleft",
                "name": name,
                "version": str(entry.get("version") or ""),
                "license": entry.get("license", "UNKNOWN"),
                "scope": "eda-runtime",
                "copyleft": bool(entry.get("copyleft")),
                "source": entry.get("source"),
                "patches": entry.get("patches"),
                "verification": "deploy/copyleft_sources.yaml",
            }
        )
    return {
        "schema_version": "1.0",
        "format": "osw-sbom",
        "generated_at": generated_at or _utc_now(),
        "project": {
            "name": "OpenSilicon Workstation",
            "version": "1.0.0",
            "license": "Apache-2.0",
        },
        "components": components,
        "component_count": len(components),
        "e3_assertions": {
            "included_in_deterministic_fields": False,
            "boundary": E3_BOUNDARY,
        },
        "license_check": {
            "status": license_report["status"],
            "checked": license_report["checked"],
            "violations": license_report["violations"],
        },
        "copyleft_image": copyleft.get("image"),
        "source_notice": copyleft.get("source_notice"),
    }


def build_compliance_matrix(
    *,
    sbom: Mapping[str, Any],
    copyleft_path: Path = DEFAULT_COPYLEFT,
    whitelist_path: Path = DEFAULT_WHITELIST,
) -> dict[str, Any]:
    copyleft = yaml.safe_load(Path(copyleft_path).read_text(encoding="utf-8"))
    required = ("opensta", "klayout", "iverilog", "verilator")
    components = copyleft.get("components") or {}
    copyleft_rows = []
    for name in required:
        entry = components.get(name)
        copyleft_rows.append(
            {
                "component": name,
                "present": isinstance(entry, Mapping),
                "license": entry.get("license") if isinstance(entry, Mapping) else None,
                "source": entry.get("source") if isinstance(entry, Mapping) else None,
                "version": entry.get("version") if isinstance(entry, Mapping) else None,
                "patches": entry.get("patches") if isinstance(entry, Mapping) else None,
                "usage_boundary": "独立进程/独立容器调用（聚合，非衍生）",
                "source_offer_ok": bool(
                    isinstance(entry, Mapping)
                    and entry.get("source")
                    and entry.get("version")
                    and entry.get("license")
                ),
            }
        )
    license_report = run_license_check(Path(whitelist_path))
    copyleft_ok = all(row["source_offer_ok"] for row in copyleft_rows)
    return {
        "schema_version": "1.0",
        "kind": "compliance_matrix",
        "generated_at": sbom.get("generated_at"),
        "license_check_status": license_report["status"],
        "license_check_violations": license_report["violations"],
        "copyleft_components": copyleft_rows,
        "copyleft_source_offers_complete": copyleft_ok,
        "sbom_component_count": sbom.get("component_count"),
        "e3_assertions_excluded_from_sbom": True,
        "four_kinds_of_free": FOUR_FREES,
        "m_level_admission": {
            "license_whitelist": license_report["status"] == "pass",
            "compose_up_no_manual_build": "compose 自动 build 路径见 deploy/；M3 阶段已实测 docker compose up -d osw 与 /health 200（记录见 docs/记录/验收报告/阶段-4-v0.4.0-m3-2026-12-22.md 与 evidence/m3/compose-smoke.json）",
            "ci_independent_smoke_test": "deploy/compose smoke 入口 python -m ci.compose_smoke；PR CI 配置见 .github/workflows/pr-smoke.yml，远端 Actions 运行结果尚未观测（L-1）",
        },
        "boundary": "工程实践口径，非法律意见；发布前逐项核对固定 commit 的 LICENSE 原文与 copyleft 源码提供形式",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.sbom")
    parser.add_argument("--output", default=str(DEFAULT_SBOM_OUTPUT))
    parser.add_argument("--matrix-output", default=str(DEFAULT_MATRIX_OUTPUT))
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    sbom = build_sbom()
    matrix = build_compliance_matrix(sbom=sbom)
    if not args.no_write:
        for path, payload in (
            (Path(args.output), sbom),
            (Path(args.matrix_output), matrix),
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
    print(json.dumps({"sbom": sbom, "compliance_matrix": matrix}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if sbom["license_check"]["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
