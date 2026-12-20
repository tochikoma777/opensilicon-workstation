"""Core contracts: RunManifest, RunEvent, and EvidenceBundle."""

from .common import ContractError, canonical_json_bytes, sha256_json
from .event import (
    EVENT_SCHEMA_VERSION,
    compute_payload_hash,
    create_event,
    validate_event,
)
from .evidence import (
    CRITERION_RESULTS,
    aggregate_criteria,
    build_checksum_manifest,
    validate_evidence,
    validate_self_contained_html,
    verify_bundle_files,
)
from .manifest import (
    MANIFEST_SCHEMA_VERSION,
    compute_manifest_digest,
    create_manifest,
    validate_manifest,
)

__all__ = [
    "CRITERION_RESULTS",
    "ContractError",
    "EVENT_SCHEMA_VERSION",
    "MANIFEST_SCHEMA_VERSION",
    "aggregate_criteria",
    "build_checksum_manifest",
    "canonical_json_bytes",
    "compute_manifest_digest",
    "compute_payload_hash",
    "create_event",
    "create_manifest",
    "sha256_json",
    "validate_event",
    "validate_evidence",
    "validate_manifest",
    "validate_self_contained_html",
    "verify_bundle_files",
]
