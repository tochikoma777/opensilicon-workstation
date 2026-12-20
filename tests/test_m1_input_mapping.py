"""M1 input mapping matrix and S0/S1 mode projection tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orchestrator import EventStore, Orchestrator
from orchestrator.contracts import ContractError, create_manifest
from orchestrator.input_mapping import (
    build_input_mapping,
    validate_input_mapping_record,
)
from web.backend.app import create_app

ROOT = Path(__file__).resolve().parents[1]


def make_manifest(run_id: str) -> dict:
    return create_manifest(
        {
            "run_id": run_id,
            "input_snapshot": {
                "source_digests": [
                    {"path_or_uri": "demo/uart_apb/spec.md", "sha256": "a" * 64}
                ],
                "resolved_config": {"pdk": "sky130a", "threads": 1},
                "dag_revision": "dag-v1",
                "policy_revision": "policy-v1",
                "pdk": {"id": "sky130a", "digest": "volare-sky130a-golden"},
                "tools": [
                    {
                        "name": "librelane",
                        "version_commit": "golden-commit",
                        "image_digest": "sha256:golden",
                    }
                ],
                "environment": {
                    "threads": 1,
                    "cpu_arch": "x86_64",
                    "build": "container",
                    "seed_set": [1, 2],
                    "env_allowlist": [],
                },
                "llm": {"mode": "disabled"},
            },
            "parent_run_id": None,
            "retry_of": None,
            "approvals": [],
            "reproduce_command": f"osw reproduce {run_id}",
            "created_at": "2026-12-20T00:00:00Z",
        }
    )


@pytest.mark.parametrize(
    "inputs,expected_s0,expected_s1",
    [
        ((True, False, False), "generate", "rtl_gen"),
        ((True, True, False), "validate", "rtl_gen"),
        ((False, True, False), "validate_degraded", "rtl_gen"),
        ((True, False, True), "generate", "review"),
        ((True, True, True), "validate", "review"),
        ((False, True, True), "validate_degraded", "review"),
        ((False, False, True), "extract_minimal", "review"),
    ],
)
def test_input_mapping_matrix_selects_s0_and_s1_modes(
    inputs, expected_s0, expected_s1
):
    has_requirement, has_spec, has_rtl = inputs
    mapping = build_input_mapping(
        has_requirement=has_requirement,
        has_spec=has_spec,
        has_rtl=has_rtl,
    )
    assert mapping["s0_mode"] == expected_s0
    assert mapping["s1_mode"] == expected_s1
    assert mapping["start_node"] == "S0"
    assert mapping["skipped_nodes"] == []
    validate_input_mapping_record(mapping)


def test_validate_degraded_marks_missing_requirement_and_keeps_source_readonly():
    mapping = build_input_mapping(
        has_requirement=False, has_spec=True, has_rtl=False
    )
    assert mapping["s0_mode"] == "validate_degraded"
    assert mapping["validate_degraded"] is True
    assert mapping["user_source_readonly"] is True
    assert any("缺少需求原文" in item for item in mapping["warnings"])
    assert "S0(validate_degraded)" in mapping["path_preview"]


def test_extract_minimal_from_rtl_is_marked_inferred():
    mapping = build_input_mapping(
        has_requirement=False, has_spec=False, has_rtl=True
    )
    assert mapping["s0_mode"] == "extract_minimal"
    assert mapping["s1_mode"] == "review"
    assert any("推断" in item for item in mapping["warnings"])


def test_explicit_skip_requires_reason_and_encodes_skipped_nodes():
    with pytest.raises(ContractError) as caught:
        build_input_mapping(
            has_requirement=False, has_spec=True, has_rtl=False, skip_s0=True
        )
    assert caught.value.code == "MISSING_SKIP_REASON"

    mapping = build_input_mapping(
        has_requirement=False,
        has_spec=True,
        has_rtl=True,
        skip_s0=True,
        skip_s1=True,
        skip_s0_reason="user supplied spec",
        skip_s1_reason="user supplied RTL",
    )
    assert mapping["s0_mode"] == "SKIPPED"
    assert mapping["s1_mode"] == "SKIPPED"
    assert mapping["start_node"] == "S2"
    assert mapping["skipped_nodes"] == [
        {"node_id": "S0", "reason": "user supplied spec"},
        {"node_id": "S1", "reason": "user supplied RTL"},
    ]
    validate_input_mapping_record(mapping)

    only_s1 = build_input_mapping(
        has_requirement=True,
        has_spec=False,
        has_rtl=True,
        skip_s1=True,
        skip_s1_reason="review later",
    )
    assert only_s1["s0_mode"] == "generate"
    assert only_s1["s1_mode"] == "SKIPPED"
    assert only_s1["start_node"] == "S0"


def test_missing_inputs_and_bad_types_are_rejected():
    with pytest.raises(ContractError) as caught:
        build_input_mapping(has_requirement=False, has_spec=False, has_rtl=False)
    assert caught.value.code == "NO_INPUT"

    with pytest.raises(ContractError) as caught:
        build_input_mapping(
            has_requirement="yes",  # type: ignore[arg-type]
            has_spec=True,
            has_rtl=False,
        )
    assert caught.value.code == "INVALID_INPUT_MAPPING"

    with pytest.raises(ContractError) as caught:
        validate_input_mapping_record({"s0_mode": "nope"})
    assert caught.value.code == "INVALID_INPUT_MAPPING"


def _create_run_with_mapping(tmp_path: Path, mapping: dict) -> Path:
    db_path = tmp_path / "events.sqlite3"
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        orch.handle(
            "create_run",
            run_id="run-m1-map",
            payload={
                "manifest": make_manifest("run-m1-map"),
                "input_mapping": mapping,
            },
            idempotency_key="create-m1-map",
        )
    return db_path


def test_run_requested_persists_mapping_and_flow_projects_modes_and_skipped(tmp_path):
    mapping = build_input_mapping(
        has_requirement=False,
        has_spec=True,
        has_rtl=True,
        skip_s0=True,
        skip_s0_reason="user supplied spec",
        skip_s1=True,
        skip_s1_reason="user supplied RTL",
    )
    db_path = _create_run_with_mapping(tmp_path, mapping)
    with TestClient(create_app(db_path)) as client:
        flow = client.get("/api/v1/runs/run-m1-map/flow").json()
        projected = client.get("/api/v1/runs/run-m1-map/input-mapping")
    assert projected.status_code == 200
    payload = projected.json()
    assert payload["configured"] is True
    assert payload["s0_mode"] == "SKIPPED"
    assert payload["s1_mode"] == "SKIPPED"
    assert payload["user_source_readonly"] is False
    assert payload["nodes"]["S0"]["status"] == "SKIPPED"
    assert payload["nodes"]["S1"]["status"] == "SKIPPED"
    by_id = {node["id"]: node for node in flow["nodes"]}
    assert by_id["S0"]["status"] == "SKIPPED"
    assert by_id["S0"]["status"] != "SUCCEEDED"
    assert by_id["S0"]["mode"] == "SKIPPED"
    assert by_id["S1"]["mode"] == "SKIPPED"
    assert flow["s0_mode"] == "SKIPPED"
    assert flow["s1_mode"] == "SKIPPED"


def test_validate_mapping_projects_user_source_readonly(tmp_path):
    mapping = build_input_mapping(
        has_requirement=True, has_spec=True, has_rtl=False
    )
    db_path = _create_run_with_mapping(tmp_path, mapping)
    with TestClient(create_app(db_path)) as client:
        payload = client.get("/api/v1/runs/run-m1-map/input-mapping").json()
    assert payload["s0_mode"] == "validate"
    assert payload["s1_mode"] == "rtl_gen"
    assert payload["user_source_readonly"] is True
    assert payload["nodes"]["S0"]["status"] == "PENDING"


def test_input_mapping_preview_api():
    with TestClient(create_app("missing.sqlite3")) as client:
        response = client.post(
            "/api/v1/input-mapping",
            json={"has_requirement": True, "has_spec": True, "has_rtl": False},
        )
        assert response.status_code == 200
        assert response.json()["s0_mode"] == "validate"
        assert response.json()["s1_mode"] == "rtl_gen"

        bad = client.post(
            "/api/v1/input-mapping",
            json={"has_spec": True, "skip_s0": True},
        )
        assert bad.status_code == 400
        assert bad.json()["code"] == "MISSING_SKIP_REASON"

        no_input = client.post("/api/v1/input-mapping", json={})
        assert no_input.status_code == 400
        assert no_input.json()["code"] == "NO_INPUT"
