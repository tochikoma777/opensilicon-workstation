"""M0 hand-flow workspace and manifest preparation tests."""

from __future__ import annotations

from pathlib import Path

import yaml

from ci.m0_flow import (
    build_m0_manifest,
    dag_revision,
    policy_revision,
    prepare_workspace,
)
from orchestrator.contracts import validate_manifest

ROOT = Path(__file__).resolve().parents[1]


def test_prepare_workspace_copies_hand_spec_inputs(tmp_path):
    workspace = prepare_workspace(tmp_path / "ws", threads=4)
    assert (workspace / "config.yaml").is_file()
    config = yaml.safe_load((workspace / "config.yaml").read_text(encoding="utf-8"))
    assert config["DESIGN_NAME"] == "uart_top"
    assert config["ROUTING_CORES"] == 4
    assert config["PDK"] == "sky130A"
    for name in ("fifo.v", "uart_tx.v", "uart_rx.v", "uart_top.v"):
        assert (workspace / "rtl" / name).is_file()
    assert (ROOT / "demo/uart_apb/spec.md").is_file()


def test_m0_manifest_is_locked_and_validates(tmp_path):
    workspace = prepare_workspace(tmp_path / "ws", threads=4)
    manifest = build_m0_manifest(
        "run-m0-test",
        workspace,
        threads=4,
        created_at="2026-12-20T00:00:00Z",
    )
    validate_manifest(manifest)
    snapshot = manifest["input_snapshot"]
    assert snapshot["pdk"]["digest"] == "8afc8346a57fe1ab7934ba5a6056ea8b43078e71"
    assert snapshot["tools"][0]["image_digest"] == (
        "sha256:167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e"
    )
    assert snapshot["tools"][0]["version_commit"] == "64ef80802d3d189b476636d2a6b17888c03304ee"
    assert snapshot["environment"]["threads"] == 4
    assert snapshot["llm"] == {"mode": "disabled"}
    assert len(snapshot["source_digests"]) == 6
    assert manifest["reproduce_command"] == "osw reproduce <run_id>"
    assert dag_revision() == dag_revision()
    assert policy_revision() == policy_revision()


def test_retry_manifest_preserves_lineage_and_changes_digest(tmp_path):
    workspace = prepare_workspace(tmp_path / "ws", threads=4)
    original = build_m0_manifest(
        "run-m0-a", workspace, threads=4, created_at="2026-12-20T00:00:00Z"
    )
    retry = build_m0_manifest(
        "run-m0-b",
        workspace,
        threads=4,
        retry_of="run-m0-a",
        parent_run_id="run-m0-a",
        created_at="2026-12-20T00:00:00Z",
    )
    assert retry["manifest_digest"] != original["manifest_digest"]
    assert retry["retry_of"] == "run-m0-a"
    assert original["manifest_digest"] == build_m0_manifest(
        "run-m0-a", workspace, threads=4, created_at="2026-12-20T00:00:00Z"
    )["manifest_digest"]
