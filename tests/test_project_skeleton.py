"""Structural checks for the M0 engineering skeleton."""

import importlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_DIRECTORIES = [
    "orchestrator",
    "adapters",
    "web/backend",
    "web/frontend",
    "pdk_configs/sky130a",
    "demo/uart_apb",
    "ci",
    "deploy",
    "tests",
]


def test_m0_directories_exist():
    missing = [path for path in REQUIRED_DIRECTORIES if not (ROOT / path).is_dir()]
    assert not missing, f"Missing M0 directories: {missing}"


def test_python_packages_are_importable():
    for package in ("orchestrator", "adapters", "web.backend", "ci"):
        assert importlib.import_module(package).__doc__


def test_frontend_uses_react_18_and_strict_typescript():
    package = json.loads((ROOT / "web/frontend/package.json").read_text())
    tsconfig = json.loads((ROOT / "web/frontend/tsconfig.json").read_text())
    assert package["dependencies"]["react"].startswith("18.")
    assert tsconfig["compilerOptions"]["strict"] is True


def test_m1_agent_layer_is_scaffolded():
    agents = ROOT / "agents"
    assert (agents / "__init__.py").is_file()
    for name in ("spec_review", "rtl_gen", "test_gen"):
        assert (agents / "prompts" / f"{name}.yaml").is_file()
        assert (agents / "schemas" / f"{name}.schema.json").is_file()
