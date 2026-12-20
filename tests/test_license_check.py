"""License whitelist and version-lock checks."""

from __future__ import annotations

from pathlib import Path

import yaml

from ci.license_check import (
    DEFAULT_WHITELIST,
    license_is_allowed,
    main,
    run_license_check,
)

ROOT = Path(__file__).resolve().parents[1]


def test_license_expression_whitelist_logic():
    allowed = {"MIT", "Apache-2.0", "BSD-2-Clause"}
    assert license_is_allowed("MIT", allowed)
    assert license_is_allowed("Apache-2.0 OR BSD-2-Clause", allowed)
    assert license_is_allowed("(MIT)", allowed)
    assert not license_is_allowed("GPL-3.0-only", allowed)
    assert not license_is_allowed("MIT AND GPL-3.0-only", allowed)
    assert not license_is_allowed("Proprietary", allowed)


def test_repository_dependencies_pass_license_and_version_lock():
    report = run_license_check(DEFAULT_WHITELIST)
    assert report["violations"] == []
    assert report["status"] == "pass"
    assert report["checked"]["python"] >= 30
    assert report["checked"]["node"] >= 60
    assert report["checked"]["eda"] >= 10


def test_unlisted_license_or_drifted_pin_fails(tmp_path):
    raw = yaml.safe_load(DEFAULT_WHITELIST.read_text(encoding="utf-8"))
    raw["eda"]["magic"]["license"] = "Proprietary"
    bad = tmp_path / "whitelist.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    report = run_license_check(bad)
    assert report["status"] == "fail"
    assert any(item["kind"] == "eda_license" for item in report["violations"])

    raw = yaml.safe_load(DEFAULT_WHITELIST.read_text(encoding="utf-8"))
    raw["python_packages"]["fastapi"] = "0.0.0"
    bad_pin = tmp_path / "whitelist-pin.yaml"
    bad_pin.write_text(yaml.safe_dump(raw), encoding="utf-8")
    report = run_license_check(bad_pin)
    assert any(
        item["kind"] == "python_version_drift"
        for item in report["violations"]
    )


def test_license_check_cli_json_exits_zero(capsys):
    assert main(["--json"]) == 0
    output = capsys.readouterr().out
    assert '"status": "pass"' in output


def test_license_ledger_and_copyleft_sources_exist_and_are_registered():
    licenses = (ROOT / "docs/licenses.md").read_text(encoding="utf-8")
    for field in (
        "**文件名**",
        "**当前版本**",
        "**对应 tag**",
        "**生成日期**",
        "**维护方**",
        "**上游文档**",
        "**标注约定**",
        "**本文档唯一回答的问题**",
    ):
        assert field in licenses
    assert "8afc8346a57fe1ab7934ba5a6056ea8b43078e71" in licenses
    assert "sha256:167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e" in licenses
    assert "docs/licenses.md" in (ROOT / "docs/文档维护日志.md").read_text(
        encoding="utf-8"
    )
    sources = yaml.safe_load((ROOT / "deploy/copyleft_sources.yaml").read_text(encoding="utf-8"))
    assert sources["components"]["opensta"]["copyleft"] is True
    assert sources["components"]["klayout"]["copyleft"] is True
