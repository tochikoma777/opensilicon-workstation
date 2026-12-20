"""RunManifest digest, validation, and negative cases."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest

from orchestrator.contracts import (
    ContractError,
    compute_manifest_digest,
    create_manifest,
    validate_manifest,
)

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "orchestrator/golden/manifest.golden.json"


def load_golden() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def manifest_payload() -> dict:
    golden = load_golden()
    return {
        key: value
        for key, value in golden.items()
        if key not in ("schema_version", "manifest_digest")
    }


def test_golden_manifest_is_stable_and_uses_canonical_digest():
    golden = load_golden()
    validate_manifest(golden)
    assert golden["manifest_digest"] == compute_manifest_digest(golden)
    created = create_manifest(manifest_payload())
    assert created == golden


def test_run_id_and_created_at_do_not_change_input_digest():
    golden = load_golden()
    moved = deepcopy(golden)
    moved["run_id"] = "run-golden-002"
    moved["created_at"] = "2026-12-20T01:00:00Z"
    assert compute_manifest_digest(moved) == golden["manifest_digest"]


def test_retry_lineage_changes_digest_and_preserves_parent():
    golden = load_golden()
    retry = deepcopy(golden)
    retry["run_id"] = "run-golden-retry"
    retry["parent_run_id"] = golden["run_id"]
    retry["retry_of"] = golden["run_id"]
    retry["manifest_digest"] = compute_manifest_digest(retry)
    validate_manifest(retry)
    assert retry["manifest_digest"] != golden["manifest_digest"]
    assert golden["manifest_digest"] == compute_manifest_digest(golden)


def test_missing_pdk_digest_is_rejected_with_field_error():
    golden = load_golden()
    broken = deepcopy(golden)
    broken["input_snapshot"]["pdk"].pop("digest")
    broken["manifest_digest"] = compute_manifest_digest(broken)
    with pytest.raises(ContractError) as caught:
        validate_manifest(broken)
    error = caught.value.as_dict()
    assert error["code"] == "SCHEMA_INVALID"
    assert set(error) == {"code", "message", "detail"}
    assert error["detail"]["field"] == "/input_snapshot/pdk"
    assert "digest" in error["detail"]["issue"]


def test_enabled_llm_requires_provider_model_temperature_and_seed():
    golden = load_golden()
    broken = deepcopy(golden)
    broken["input_snapshot"]["llm"] = {"mode": "enabled", "provider": "local"}
    broken["manifest_digest"] = compute_manifest_digest(broken)
    with pytest.raises(ContractError) as caught:
        validate_manifest(broken)
    assert caught.value.code == "SCHEMA_INVALID"


def test_tampered_manifest_digest_is_rejected():
    golden = load_golden()
    tampered = deepcopy(golden)
    tampered["input_snapshot"]["resolved_config"]["threads"] = 4
    with pytest.raises(ContractError) as caught:
        validate_manifest(tampered)
    assert caught.value.code == "MANIFEST_DIGEST_MISMATCH"
    assert caught.value.detail["field"] == "manifest_digest"


def test_non_utc_created_at_is_rejected():
    golden = load_golden()
    golden["created_at"] = "2026-12-20T00:00:00+08:00"
    golden["manifest_digest"] = compute_manifest_digest(golden)
    with pytest.raises(ContractError) as caught:
        validate_manifest(golden)
    assert caught.value.code == "NON_UTC_TIMESTAMP"


def test_missing_and_null_are_not_interchangeable():
    golden = load_golden()
    broken = deepcopy(golden)
    broken.pop("retry_of")
    with pytest.raises(ContractError) as caught:
        validate_manifest(broken)
    assert caught.value.code == "SCHEMA_INVALID"
