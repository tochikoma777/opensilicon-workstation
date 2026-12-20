"""Whitelist-based license check for Python, Node, and EDA dependencies."""

from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
from pathlib import Path
import re
import sys
from typing import Any, Mapping, Sequence

import yaml

DEFAULT_WHITELIST = Path(__file__).with_name("license_whitelist.yaml")
DEFAULT_NODE_MODULES = (
    Path(__file__).resolve().parents[1] / "web" / "frontend" / "node_modules"
)
ALIASES = {
    "BSD": "BSD-3-Clause",
    "MIT License": "MIT",
    "Apache Software License": "Apache-2.0",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "GNU General Public License v3 (GPLv3)": "GPL-3.0-only",
}
SKIP_PYTHON = {"opensilicon-workstation", "pip", "setuptools", "wheel"}


def canonical_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def license_is_allowed(expression: str, allowed: set[str]) -> bool:
    text = expression.strip()
    while text.startswith("(") and text.endswith(")"):
        text = text[1:-1].strip()
    if " OR " in text:
        return any(license_is_allowed(part, allowed) for part in text.split(" OR "))
    if " AND " in text:
        return all(license_is_allowed(part, allowed) for part in text.split(" AND "))
    normalized = ALIASES.get(text, text)
    return normalized in allowed


def _python_license(dist: metadata.Distribution, overrides: Mapping[str, str]) -> str:
    name = dist.metadata.get("Name") or ""
    override = overrides.get(canonical_name(name))
    if override:
        return override
    expression = dist.metadata.get("License-Expression") or dist.metadata.get("License")
    if expression:
        line = expression.strip().splitlines()[0].strip()
        if line and line.upper() != "UNKNOWN":
            return line
    for classifier in dist.metadata.get_all("Classifier") or []:
        if classifier.startswith("License ::"):
            return classifier.split(" :: ")[-1]
    return "UNKNOWN"


def collect_python(overrides: Mapping[str, str]) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for dist in metadata.distributions():
        name = dist.metadata.get("Name") or ""
        if canonical_name(name) in SKIP_PYTHON or canonical_name(name) in found:
            continue
        found[canonical_name(name)] = {
            "name": name,
            "version": dist.version,
            "license": _python_license(dist, overrides),
        }
    return found


def collect_node(node_modules: Path) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    if not node_modules.is_dir():
        return found
    for package_json in sorted(node_modules.rglob("package.json")):
        parent = package_json.parent
        valid = parent.parent.name == "node_modules" or (
            parent.parent.name.startswith("@")
            and parent.parent.parent.name == "node_modules"
        )
        if not valid:
            continue
        try:
            data = json.loads(package_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        name = data.get("name") or parent.name
        license_value = data.get("license")
        if isinstance(license_value, Mapping):
            license_value = license_value.get("type")
        found[f"{name}@{data.get('version')}"] = {
            "name": name,
            "version": str(data.get("version")),
            "license": str(license_value or "UNKNOWN"),
        }
    return found


def run_license_check(
    whitelist_path: Path | str = DEFAULT_WHITELIST,
    *,
    node_modules: Path | str = DEFAULT_NODE_MODULES,
) -> dict[str, Any]:
    whitelist = yaml.safe_load(Path(whitelist_path).read_text(encoding="utf-8"))
    allowed = set(whitelist["allowed_licenses"])
    overrides = {
        canonical_name(key): value
        for key, value in (whitelist.get("license_overrides") or {}).items()
    }
    python_pins = {
        canonical_name(key): str(value)
        for key, value in (whitelist.get("python_packages") or {}).items()
    }
    node_pins = {
        str(key): str(value)
        for key, value in (whitelist.get("node_packages") or {}).items()
    }
    violations: list[dict[str, Any]] = []
    python_found = collect_python(overrides)
    for name, info in sorted(python_found.items()):
        if not license_is_allowed(info["license"], allowed):
            violations.append(
                {
                    "kind": "python_license",
                    "package": info["name"],
                    "license": info["license"],
                }
            )
        pinned = python_pins.get(name)
        if pinned is not None and pinned != info["version"]:
            violations.append(
                {
                    "kind": "python_version_drift",
                    "package": info["name"],
                    "expected": pinned,
                    "actual": info["version"],
                }
            )
    missing_python = sorted(
        name for name in python_pins if name not in python_found
    )
    for name in missing_python:
        violations.append(
            {
                "kind": "python_package_missing",
                "package": name,
                "expected": python_pins[name],
            }
        )

    node_found = collect_node(Path(node_modules))
    for key, info in sorted(node_found.items()):
        if not license_is_allowed(info["license"], allowed):
            violations.append(
                {
                    "kind": "node_license",
                    "package": info["name"],
                    "version": info["version"],
                    "license": info["license"],
                }
            )
    direct_versions: dict[str, set[str]] = {}
    for info in node_found.values():
        direct_versions.setdefault(info["name"], set()).add(info["version"])
    for name, expected in node_pins.items():
        actual = direct_versions.get(name)
        if actual is None or expected not in actual:
            violations.append(
                {
                    "kind": "node_version_drift",
                    "package": name,
                    "expected": expected,
                    "actual": sorted(actual) if actual else None,
                }
            )

    eda = whitelist.get("eda") or {}
    for name, entry in sorted(eda.items()):
        license_value = entry.get("license", "UNKNOWN")
        if not license_is_allowed(license_value, allowed):
            violations.append(
                {
                    "kind": "eda_license",
                    "package": name,
                    "license": license_value,
                }
            )

    return {
        "status": "pass" if not violations else "fail",
        "checked": {
            "python": len(python_found),
            "node": len(node_found),
            "eda": len(eda),
        },
        "violations": violations,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.license_check")
    parser.add_argument("--whitelist", default=str(DEFAULT_WHITELIST))
    parser.add_argument("--node-modules", default=str(DEFAULT_NODE_MODULES))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = run_license_check(args.whitelist, node_modules=args.node_modules)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"license-check: {report['status'].upper()}")
        print(
            "checked: python={python} node={node} eda={eda}".format(
                **report["checked"]
            )
        )
        for violation in report["violations"]:
            print(f"  violation: {violation}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
