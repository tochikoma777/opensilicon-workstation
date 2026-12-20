"""V6 automation: sandbox baseline, tool boundaries, degradation, recovery."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest
import yaml

from adapters.base import AdapterContext
from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG, LibreLaneAdapter
from adapters.sandbox import (
    SandboxPolicy,
    SandboxViolation,
    build_sandbox_command,
    require_hitl,
    validate_environment,
    validate_seccomp_profile,
    validate_tool_command,
    validate_tool_path,
)
from orchestrator import EventStore, Orchestrator
from orchestrator.contracts import ContractError, create_manifest
from orchestrator.recovery import recovery_plan
from osw.degradation import choose_execution_mode

ROOT = Path(__file__).resolve().parents[1]
SECCOMP = ROOT / "deploy/sandbox/seccomp.json"


def locked_config(tmp_path: Path):
    raw = yaml.safe_load(DEFAULT_ADAPTER_CONFIG.read_text(encoding="utf-8"))
    raw["version_pin"] = "3.0.17"
    raw["image_digest"] = "sha256:" + "1" * 64
    config_path = tmp_path / "adapter.yaml"
    config_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return load_adapter_config(config_path, require_locked=True)


def make_policy(tmp_path: Path) -> SandboxPolicy:
    config = locked_config(tmp_path)
    workspace = tmp_path / "workspace"
    pdk = tmp_path / "pdk"
    workspace.mkdir(parents=True, exist_ok=True)
    pdk.mkdir(parents=True, exist_ok=True)
    return SandboxPolicy.from_adapter_config(
        config, workspace=workspace, pdk_root=pdk
    )


def test_container_baseline_is_nonroot_readonly_default_deny_and_limited(tmp_path):
    policy = make_policy(tmp_path)
    command = list(
        build_sandbox_command(
            policy, ["librelane", "--pdk-root", "/pdk", "--run-tag", "m0", "/work/config.yaml"]
        )
    )
    assert command[:3] == ["docker", "run", "--rm"]
    for flag in (
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--security-opt=apparmor=docker-default",
        f"--security-opt=seccomp={SECCOMP.resolve()}",
        "--memory=8g",
        "--cpus=4.0",
        "--pids-limit=256",
        "--ulimit=nofile=1024:1024",
    ):
        assert flag in command
    user_index = command.index("--user")
    uid = command[user_index + 1].split(":", 1)[0]
    assert uid not in ("0", "root")
    assert command.count("--mount") == 2
    mounts = [command[i + 1] for i, item in enumerate(command) if item == "--mount"]
    assert all("docker.sock" not in mount for mount in mounts)
    assert any("readonly" in mount and "/pdk" in mount for mount in mounts)
    assert any("source=" in mount and "/work" in mount for mount in mounts)
    image_index = command.index(policy.image_ref)
    assert command[image_index + 1] == "librelane"
    assert "--env" in command and "HOME=/tmp" in command


def test_seccomp_profile_is_default_deny_and_invalid_profiles_are_rejected(tmp_path):
    validate_seccomp_profile(SECCOMP)
    data = json.loads(SECCOMP.read_text(encoding="utf-8"))
    assert data["defaultAction"] == "SCMP_ACT_ERRNO"
    bad = tmp_path / "bad-seccomp.json"
    bad.write_text(
        json.dumps({"defaultAction": "SCMP_ACT_ALLOW", "syscalls": []}),
        encoding="utf-8",
    )
    with pytest.raises(SandboxViolation) as caught:
        validate_seccomp_profile(bad)
    assert caught.value.code == "SECCOMP_NOT_DENY_BY_DEFAULT"
    with pytest.raises(SandboxViolation) as caught:
        validate_seccomp_profile(tmp_path / "missing.json")
    assert caught.value.code == "SECCOMP_MISSING"


def test_sandbox_policy_rejects_network_root_writable_and_capability_drift(tmp_path):
    base = make_policy(tmp_path)
    replacements = [
        ({"network": "bridge"}, "NETWORK_NOT_DENIED"),
        ({"readonly_rootfs": False}, "ROOTFS_WRITABLE"),
        ({"cap_drop": ("NET_RAW",)}, "CAPABILITIES_NOT_DROPPED"),
        ({"user": "0:0"}, "RUNNING_AS_ROOT"),
        ({"no_new_privileges": False}, "PRIVILEGE_ESCALATION"),
        ({"cpus": 0}, "INVALID_RESOURCE_LIMIT"),
    ]
    for changes, expected in replacements:
        policy = SandboxPolicy(**{**base.__dict__, **changes})
        with pytest.raises(SandboxViolation) as caught:
            build_sandbox_command(policy, ["librelane"])
        assert caught.value.code == expected


def test_tool_boundary_path_command_env_and_hitl(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    allowed = workspace / "rtl/top.v"
    allowed.parent.mkdir()
    allowed.write_text("module top; endmodule\n", encoding="utf-8")
    assert validate_tool_path(allowed, [workspace]) == allowed.resolve()

    outside = tmp_path / "outside.v"
    outside.write_text("bad", encoding="utf-8")
    with pytest.raises(SandboxViolation) as caught:
        validate_tool_path(outside, [workspace])
    assert caught.value.code == "PATH_OUTSIDE_ALLOWLIST"
    escape = workspace / "escape.v"
    escape.symlink_to(outside)
    with pytest.raises(SandboxViolation):
        validate_tool_path(escape, [workspace])
    with pytest.raises(SandboxViolation) as caught:
        validate_tool_path("../outside.v", [workspace])
    assert caught.value.code == "PATH_TRAVERSAL"

    assert validate_tool_command(
        ["librelane", "--pdk-root", "/pdk"], ["librelane"]
    ) == ("librelane", "--pdk-root", "/pdk")
    for argv in (
        ["rm", "-rf", "/"],
        ["curl", "http://example.invalid"],
        ["librelane", "--config", "a.yaml;cat /etc/passwd"],
        ["librelane", "$(whoami)"],
    ):
        with pytest.raises(SandboxViolation):
            validate_tool_command(argv, ["librelane"])

    assert validate_environment({"HOME": "/tmp", "LANG": "C.UTF-8"}) == {
        "HOME": "/tmp",
        "LANG": "C.UTF-8",
    }
    with pytest.raises(SandboxViolation) as caught:
        validate_environment({"OPENAI_API_KEY": "secret"})
    assert caught.value.code == "ENV_NOT_ALLOWED"
    with pytest.raises(SandboxViolation):
        validate_environment({"HOME": "secret=token=abc"})
    with pytest.raises(SandboxViolation) as caught:
        validate_environment({"HOME": "/tmp", "SECRET_TOKEN": "x"}, ["HOME", "SECRET_TOKEN"])
    assert caught.value.code == "SECRET_IN_ENV"

    require_hitl("read_report")
    with pytest.raises(SandboxViolation) as caught:
        require_hitl("delete")
    assert caught.value.code == "HITL_REQUIRED"
    require_hitl("delete", approved=True)


def test_adapter_prepare_uses_sandbox_policy(tmp_path):
    config_path = tmp_path / "adapter.yaml"
    raw = yaml.safe_load(DEFAULT_ADAPTER_CONFIG.read_text(encoding="utf-8"))
    raw["version_pin"] = "3.0.17"
    raw["image_digest"] = "sha256:" + "1" * 64
    config_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "config.yaml").write_text("DESIGN_NAME: uart_top\n", encoding="utf-8")
    pdk = tmp_path / "pdk"
    pdk.mkdir()
    adapter = LibreLaneAdapter(config_path, executor=lambda _prepared: None)
    prepared = adapter.prepare(
        AdapterContext(
            workspace=workspace,
            config_file="config.yaml",
            pdk_root=pdk,
            run_tag="sandbox-test",
        )
    )
    command = list(prepared.command)
    assert "--network=none" in command
    assert "--read-only" in command
    assert any(flag.startswith("--security-opt=seccomp=") for flag in command)
    assert any(flag.startswith("--memory=") for flag in command)


def test_llm_unavailable_degrades_to_manual_without_claiming_success():
    available = choose_execution_mode(llm_available=True)
    assert available.mode == "agent" and available.degraded is False
    manual = choose_execution_mode(
        llm_available=False, reason="local model process absent"
    )
    assert manual.mode == "manual"
    assert manual.degraded is True
    assert manual.requires_manual is True
    assert "local model process absent" in manual.reason
    blocked = choose_execution_mode(llm_available=False, manual_available=False)
    assert blocked.mode == "blocked" and blocked.degraded is True


def test_disaster_recovery_reconciles_pending_intent_without_rescheduling(tmp_path):
    manifest = create_manifest(
        {
            "run_id": "run-recovery",
            "input_snapshot": {
                "source_digests": [
                    {"path_or_uri": "demo/uart_apb/spec.md", "sha256": "a" * 64}
                ],
                "resolved_config": {"threads": 1},
                "dag_revision": "dag-v1",
                "policy_revision": "policy-v1",
                "pdk": {"id": "sky130a", "digest": "pdk-digest"},
                "tools": [
                    {
                        "name": "librelane",
                        "version_commit": "pin",
                        "image_digest": "sha256:image",
                    }
                ],
                "environment": {
                    "threads": 1,
                    "cpu_arch": "x86_64",
                    "build": "container",
                    "seed_set": [1],
                    "env_allowlist": [],
                },
                "llm": {"mode": "disabled"},
            },
            "parent_run_id": None,
            "retry_of": None,
            "approvals": [],
            "reproduce_command": "osw reproduce run-recovery",
            "created_at": "2026-12-20T00:00:00Z",
        }
    )
    db_path = tmp_path / "events.sqlite3"
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        counter = 0

        def command(name, payload):
            nonlocal counter
            counter += 1
            return orch.handle(
                name,
                run_id="run-recovery",
                payload=payload,
                idempotency_key=f"recovery-{counter}",
            )

        command(
            "create_run",
            {
                "manifest": manifest,
                "skipped_nodes": [
                    {"node_id": "S0", "reason": "manual"},
                    {"node_id": "S1", "reason": "manual"},
                    {"node_id": "S2'", "reason": "optional"},
                    {"node_id": "S5b", "reason": "optional"},
                ],
            },
        )
        command("start_run", {})
        for gate in ("G1", "G2"):
            command("open_gate", {"node_id": gate})
            current = orch.replay("run-recovery")
            command(
                "submit_review",
                {"gate": gate, "decision": "approve", **current.binding},
            )
        command("schedule_node", {"node_id": "S2"})
        command("start_node", {"node_id": "S2"})
        intent = command(
            "record_intent",
            {"node_id": "S2", "intent": {"command": "librelane"}},
        )
        intent_id = intent["events"][0]["event_id"]

    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        plan = recovery_plan(store, "run-recovery")
        assert plan["requires_reconciliation"] is True
        assert plan["pending_intents"][0]["node_id"] == "S2"
        assert plan["ready_nodes"] == []
        assert plan["action"] == "reconcile_artifacts_then_record_result"
        orch.handle(
            "record_result",
            run_id="run-recovery",
            payload={
                "node_id": "S2",
                "status": "SUCCEEDED",
                "intent_event_id": intent_id,
                "result": {"exit_code": 0},
            },
            idempotency_key="recovery-finish",
        )
        after = recovery_plan(store, "run-recovery")
        assert after["requires_reconciliation"] is False
        assert after["pending_intents"] == []
        assert "S3" in after["ready_nodes"]
