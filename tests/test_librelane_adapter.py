"""LibreLane adapter configuration, parser, criterion, and lifecycle tests."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import pytest
import yaml

from adapters.base import AdapterContext, AdapterError, ExecutionOutcome
from adapters.config import load_adapter_config
from adapters.expr import evaluate_exit_criteria, evaluate_expression
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG, LibreLaneAdapter
from adapters.librelane.parser import (
    normalize_metrics,
    parse_metrics_file,
    parse_progress,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/librelane"


def locked_config(tmp_path: Path) -> Path:
    raw = yaml.safe_load(DEFAULT_ADAPTER_CONFIG.read_text(encoding="utf-8"))
    raw["version_pin"] = "3.0.17"
    raw["image_digest"] = "sha256:" + "1" * 64
    path = tmp_path / "adapter-locked.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return path


def make_context(tmp_path: Path) -> AdapterContext:
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True)
    (workspace / "config.yaml").write_text("DESIGN_NAME: uart_top\n", encoding="utf-8")
    pdk = tmp_path / "pdk"
    pdk.mkdir(parents=True)
    return AdapterContext(
        workspace=workspace,
        config_file="config.yaml",
        pdk_root=pdk,
        run_tag="m0-test",
        baseline={"area_um2": 1200.0, "wns_ns": 0.1},
    )


def fake_executor(metrics: dict | None = None, returncode: int = 0):
    fixture = (FIXTURES / "metrics.json").read_text(encoding="utf-8")

    def execute(prepared):
        run_dir = prepared.run_dir
        (run_dir / "final/gds").mkdir(parents=True)
        if metrics is None:
            (run_dir / "final/metrics.json").write_text(fixture, encoding="utf-8")
        else:
            (run_dir / "final/metrics.json").write_text(
                json.dumps(metrics), encoding="utf-8"
            )
        gds = b"stream-out-fixture"
        (run_dir / "final/gds/uart_top.gds").write_bytes(gds)
        (run_dir / "logs").mkdir()
        (run_dir / "logs/flow.log").write_text(
            (FIXTURES / "flow.log").read_text(encoding="utf-8"), encoding="utf-8"
        )
        return ExecutionOutcome(
            returncode=returncode,
            stdout="Starting…\nFlow complete.\n",
            stderr="",
        )

    return execute


def test_shipped_adapter_config_is_locked_and_complete():
    config = load_adapter_config(DEFAULT_ADAPTER_CONFIG, require_locked=True)
    assert config.name == "librelane"
    assert config.version_pin == "3.0.17"
    assert config.image_digest == (
        "sha256:167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e"
    )
    assert config.deterministic is False
    assert config.metric_schema["wns_ns"]["direction"] == "higher_is_better"
    assert len(config.progress_anchors) == 10


def test_prepare_with_shipped_locked_config(tmp_path):
    context = make_context(tmp_path)
    adapter = LibreLaneAdapter(DEFAULT_ADAPTER_CONFIG, executor=fake_executor())
    prepared = adapter.prepare(context)
    assert prepared.run_tag == "m0-test"
    assert any(
        flag == "ghcr.io/librelane/librelane@" + adapter.config.image_digest
        for flag in prepared.command
    )


def test_prepare_builds_sandboxed_docker_command_without_shell(tmp_path):
    context = make_context(tmp_path)
    adapter = LibreLaneAdapter(
        locked_config(tmp_path), executor=fake_executor()
    )
    prepared = adapter.prepare(context)
    command = list(prepared.command)
    assert command[:3] == ["docker", "run", "--rm"]
    for flag in (
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user",
        "HOME=/tmp",
        "--tmpfs",
    ):
        assert flag in command
    image_ref = f"ghcr.io/librelane/librelane@sha256:{'1' * 64}"
    image_index = command.index(image_ref)
    assert command[image_index + 1 :] == [
        "librelane",
        "--manual-pdk",
        "--pdk-root",
        "/pdk",
        "--jobs",
        "4",
        "--hide-progress-bar",
        "--run-tag",
        "m0-test",
        "/work/config.yaml",
    ]
    assert f"type=bind,source={context.workspace.resolve()},target=/work" in command
    assert (
        f"type=bind,source={context.pdk_root.resolve()},target=/pdk,readonly"
        in command
    )
    assert prepared.run_dir == context.workspace / "runs/m0-test"


def test_full_adapter_lifecycle_collects_real_shaped_artifacts(tmp_path):
    adapter = LibreLaneAdapter(
        locked_config(tmp_path), executor=fake_executor()
    )
    prepared = adapter.prepare(make_context(tmp_path))
    outcome = adapter.run()
    assert outcome.returncode == 0
    assert (prepared.workspace / "adapter-m0-test.stdout.log").is_file()
    collected = adapter.collect()
    assert collected["primary_gds"].endswith("final/gds/uart_top.gds")
    gds_artifact = next(
        item for item in collected["artifacts"] if item["kind"] == "gds"
    )
    assert gds_artifact["uri"].endswith("final/gds/uart_top.gds")
    assert gds_artifact["sha256"] == sha256(b"stream-out-fixture").hexdigest()
    assert collected["progress"]["fraction"] == 1.0
    assert collected["progress"]["last"] == adapter.config.progress_anchors[-1]

    metrics = adapter.metrics()
    assert metrics["area_um2"]["value"] == 1234.5
    assert metrics["area_um2"]["delta"] == 34.5
    assert metrics["area_um2"]["verdict"] == "INCONCLUSIVE"
    assert metrics["area_um2"]["comparison"] == "unevaluated"
    assert metrics["wns_ns"]["verdict"] == "PASS"
    assert metrics["drc_violations"]["verdict"] == "PASS"
    assert metrics["lvs_match"]["verdict"] == "PASS"
    assert metrics["instance_count"]["value"] == 42

    evidence = adapter.evidence()
    assert evidence["exit_criteria"]["result"] == "pass"
    assert evidence["adapter"] == "librelane"
    assert evidence["returncode"] == 0
    assert "metrics" in evidence and "artifacts" in evidence


def test_failed_metrics_make_exit_criteria_fail_or_unevaluated(tmp_path):
    failing = {
        "design__area": 1234.5,
        "design__instance__count": 42,
        "timing__setup__wns": -0.2,
        "manufacturing__drc__errors": 3,
        "manufacturing__lvs__match": "MATCH",
    }
    adapter = LibreLaneAdapter(
        locked_config(tmp_path), executor=fake_executor(metrics=failing)
    )
    adapter.prepare(make_context(tmp_path))
    adapter.run()
    adapter.collect()
    metrics = adapter.metrics()
    assert metrics["wns_ns"]["verdict"] == "FAIL"
    assert metrics["drc_violations"]["verdict"] == "FAIL"
    assert adapter.evidence()["exit_criteria"]["result"] == "fail"

    adapter = LibreLaneAdapter(
        locked_config(tmp_path), executor=fake_executor(metrics={})
    )
    adapter.prepare(make_context(tmp_path / "missing"))
    adapter.run()
    adapter.collect()
    assert adapter.metrics()["wns_ns"]["verdict"] == "INCONCLUSIVE"
    assert adapter.evidence()["exit_criteria"]["result"] == "unevaluated"


def test_parser_handles_csv_json_flattening_and_aliases(tmp_path):
    raw, normalized = parse_metrics_file(FIXTURES / "metrics.json"), None
    normalized = normalize_metrics(raw)
    assert normalized == {
        "area_um2": 1234.5,
        "wns_ns": 0.125,
        "drc_violations": 0,
        "lvs_match": True,
        "instance_count": 42,
    }
    kv_csv = tmp_path / "kv.csv"
    kv_csv.write_text("metric,value\nwns_ns,0.25\nlvs_match,mismatch\n", encoding="utf-8")
    assert parse_metrics_file(kv_csv) == {"wns_ns": 0.25, "lvs_match": "mismatch"}
    wide_csv = tmp_path / "wide.csv"
    wide_csv.write_text(
        "design__area,manufacturing__drc__errors\n999.5,0\n", encoding="utf-8"
    )
    assert parse_metrics_file(wide_csv)["design__area"] == 999.5


def test_progress_anchors_and_safe_expression_evaluator():
    anchors = load_adapter_config(DEFAULT_ADAPTER_CONFIG).progress_anchors
    progress = parse_progress(
        (FIXTURES / "flow.log").read_text(encoding="utf-8"), anchors
    )
    assert progress["matched"] == list(anchors)
    assert progress["last"] == anchors[-1]

    values = {"drc_violations": 0, "lvs_match": True, "wns_ns": 0.0}
    assert evaluate_expression(
        "drc_violations == 0 && lvs_match == true && wns_ns >= 0.0", values
    ) is True
    assert evaluate_expression("missing >= 0", values) is None
    assert evaluate_exit_criteria("missing >= 0", values)["result"] == "unevaluated"
    with pytest.raises(AdapterError):
        evaluate_expression("__import__('os').system('true')", values)
