"""M0 hand-driven uart_apb execution helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
from typing import Any, Mapping

import yaml

from adapters.base import AdapterContext, ExecutionOutcome
from adapters.config import load_adapter_config
from adapters.librelane.adapter import DEFAULT_ADAPTER_CONFIG, LibreLaneAdapter
from orchestrator.contracts import canonical_json_bytes, create_manifest
from orchestrator.dag import default_dag

ROOT = Path(__file__).resolve().parents[1]
DEMO_ROOT = ROOT / "demo" / "uart_apb"
LIBRELANE_COMMIT = "64ef80802d3d189b476636d2a6b17888c03304ee"


def sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dag_revision() -> str:
    nodes = []
    for node_id in default_dag().topological_order:
        spec = default_dag().node(node_id)
        nodes.append(
            {
                "id": node_id,
                "title": spec.title,
                "kind": spec.kind,
                "depends_on": list(spec.depends_on),
                "skippable": spec.skippable,
            }
        )
    return sha256(canonical_json_bytes(nodes)).hexdigest()


def policy_revision() -> str:
    material = {
        "seccomp_sha256": sha256_file(ROOT / "deploy/sandbox/seccomp.json"),
        "adapter_sha256": sha256_file(DEFAULT_ADAPTER_CONFIG),
    }
    return sha256(canonical_json_bytes(material)).hexdigest()


def prepare_workspace(workspace: Path, *, threads: int = 4) -> Path:
    workspace = workspace.resolve()
    if workspace.exists():
        raise FileExistsError(f"Workspace already exists: {workspace}")
    (workspace / "rtl").mkdir(parents=True)
    for source in sorted((DEMO_ROOT / "rtl").glob("*.v")):
        shutil.copy2(source, workspace / "rtl" / source.name)
    (workspace / "tb").mkdir()
    for source in sorted((DEMO_ROOT / "tb").glob("*.v")):
        shutil.copy2(source, workspace / "tb" / source.name)
    config = yaml.safe_load((DEMO_ROOT / "config.yaml").read_text(encoding="utf-8"))
    config["ROUTING_CORES"] = threads
    (workspace / "config.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False), encoding="utf-8"
    )
    return workspace


def build_m0_manifest(
    run_id: str,
    workspace: Path,
    *,
    threads: int = 4,
    retry_of: str | None = None,
    parent_run_id: str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    adapter_config = load_adapter_config(DEFAULT_ADAPTER_CONFIG, require_locked=True)
    pdk_lock = yaml.safe_load(
        (ROOT / "pdk_configs/sky130a/pdk.yaml").read_text(encoding="utf-8")
    )
    source_files = sorted(
        path
        for path in workspace.rglob("*")
        if path.is_file() and "runs" not in path.relative_to(workspace).parts
    )
    source_digests = [
        {
            "path_or_uri": path.relative_to(workspace).as_posix(),
            "sha256": sha256_file(path),
        }
        for path in source_files
    ]
    resolved_config = yaml.safe_load(
        (workspace / "config.yaml").read_text(encoding="utf-8")
    )
    timestamp = created_at or (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )
    return create_manifest(
        {
            "run_id": run_id,
            "input_snapshot": {
                "source_digests": source_digests,
                "resolved_config": resolved_config,
                "dag_revision": dag_revision(),
                "policy_revision": policy_revision(),
                "pdk": {"id": pdk_lock["id"], "digest": pdk_lock["digest"]},
                "tools": [
                    {
                        "name": adapter_config.name,
                        "version_commit": LIBRELANE_COMMIT,
                        "image_digest": adapter_config.image_digest,
                    }
                ],
                "environment": {
                    "threads": threads,
                    "cpu_arch": platform.machine(),
                    "build": "container",
                    "seed_set": [1],
                    "env_allowlist": ["HOME", "LANG", "LC_ALL"],
                },
                "llm": {"mode": "disabled"},
            },
            "parent_run_id": parent_run_id,
            "retry_of": retry_of,
            "approvals": [],
            "reproduce_command": "osw reproduce <run_id>",
            "created_at": timestamp,
        }
    )


def execute_librelane_flow(
    workspace: Path,
    run_tag: str,
    pdk_root: Path,
    *,
    baseline: Mapping[str, float] | None = None,
    executor=None,
) -> dict[str, Any]:
    adapter = LibreLaneAdapter(
        DEFAULT_ADAPTER_CONFIG,
        executor=executor,
    )
    context = AdapterContext(
        workspace=workspace,
        config_file="config.yaml",
        pdk_root=pdk_root,
        run_tag=run_tag,
        baseline=baseline or {},
        threads=4,
    )
    prepared = adapter.prepare(context)
    outcome: ExecutionOutcome = adapter.run()
    collected = adapter.collect()
    metrics = adapter.metrics()
    evidence = adapter.evidence()
    return {
        "prepared": prepared,
        "outcome": outcome,
        "collected": collected,
        "metrics": metrics,
        "evidence": evidence,
    }


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
