"""RunManifest construction and validation."""

from __future__ import annotations

from copy import deepcopy
import secrets
from typing import Any, Mapping

from .common import (
    ContractError,
    canonical_json_bytes,
    ensure_utc_timestamp,
    sha256_bytes,
    validate_schema,
)

MANIFEST_SCHEMA_VERSION = "1.0"
_DIGEST_EXCLUDED = {"manifest_digest", "run_id", "created_at"}


def compute_manifest_digest(manifest: Mapping[str, Any]) -> str:
    material = {
        key: value for key, value in manifest.items() if key not in _DIGEST_EXCLUDED
    }
    return sha256_bytes(canonical_json_bytes(material))


def create_manifest(payload: Mapping[str, Any]) -> dict[str, Any]:
    manifest = deepcopy(dict(payload))
    manifest.setdefault("schema_version", MANIFEST_SCHEMA_VERSION)
    manifest["manifest_digest"] = "0" * 64
    validate_schema(manifest, "run_manifest")
    manifest["manifest_digest"] = compute_manifest_digest(manifest)
    validate_manifest(manifest)
    return manifest


def validate_manifest(
    manifest: Mapping[str, Any], *, verify_digest: bool = True
) -> None:
    validate_schema(manifest, "run_manifest")
    ensure_utc_timestamp(manifest["created_at"], "created_at")
    if verify_digest:
        expected = compute_manifest_digest(manifest)
        if not secrets.compare_digest(manifest["manifest_digest"], expected):
            raise ContractError(
                "MANIFEST_DIGEST_MISMATCH",
                "manifest_digest does not match the frozen manifest payload",
                {
                    "field": "manifest_digest",
                    "expected": expected,
                    "fix": "Recompute manifest_digest from canonical JSON inputs",
                },
            )
