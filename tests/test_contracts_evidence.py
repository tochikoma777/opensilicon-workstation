"""EvidenceBundle schema, Criterion aggregation, and offline bundle tests."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest

from orchestrator.contracts import (
    CRITERION_RESULTS,
    ContractError,
    aggregate_criteria,
    build_checksum_manifest,
    sha256_json,
    validate_evidence,
    validate_self_contained_html,
    verify_bundle_files,
)
from orchestrator.contracts.common import sha256_bytes

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "orchestrator/golden/evidence.golden.json"
MANIFEST = ROOT / "orchestrator/golden/manifest.golden.json"


def load_evidence() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def test_golden_evidence_validates_against_golden_manifest():
    evidence = load_evidence()
    validate_evidence(evidence, manifest=load_manifest())
    assert evidence["schema_version"] == "3.0"
    assert sha256_json({"example": "stable"}) == sha256_json({"example": "stable"})


def test_manifest_drift_invalidates_evidence():
    manifest = load_manifest()
    evidence = load_evidence()
    for mutation, field in (
        (lambda item: item["pdk"].update(digest="drifted"), "pdk"),
        (
            lambda item: item["tool_digests"].update(librelane="sha256:drifted"),
            "tool_digests",
        ),
        (
            lambda item: item["environment"].update(threads=4),
            "environment.threads",
        ),
        (
            lambda item: item["environment"].update(dag_revision="dag-v2"),
            "environment.dag_revision",
        ),
    ):
        candidate = deepcopy(evidence)
        mutation(candidate)
        with pytest.raises(ContractError) as caught:
            validate_evidence(candidate, manifest=manifest)
        assert caught.value.code == "MANIFEST_MISMATCH"
        assert caught.value.detail["field"] == field


def test_skipped_or_not_enabled_section_requires_reason():
    evidence = load_evidence()
    evidence["formal"] = {"status": "SKIPPED"}
    with pytest.raises(ContractError) as caught:
        validate_evidence(evidence)
    assert caught.value.code == "SCHEMA_INVALID"
    assert caught.value.detail["field"].endswith("/formal")


def test_gds_artifact_requires_geometry_digest_and_safe_uri():
    evidence = load_evidence()
    del evidence["artifacts"][0]["geometry_digest"]
    with pytest.raises(ContractError) as caught:
        validate_evidence(evidence)
    assert caught.value.code == "SCHEMA_INVALID"
    evidence = load_evidence()
    evidence["artifacts"][0]["uri"] = "../escape.gds"
    with pytest.raises(ContractError):
        validate_evidence(evidence)


def test_r3_requires_calibrated_noise_and_t_missing_is_not_pass():
    evidence = load_evidence()
    evidence["reproducibility_level"] = "R3"
    with pytest.raises(ContractError) as caught:
        validate_evidence(evidence)
    assert caught.value.code == "SCHEMA_INVALID"

    evidence["noise"] = {
        "method": "paired",
        "n_runs": 3,
        "profiles": [
            {"metric": "wns", "T_low": -0.1, "T_high": 0.1, "seed_set_ref": "seed-1"}
        ],
        "verdicts": [],
    }
    with pytest.raises(ContractError) as caught:
        validate_evidence(evidence)
    assert caught.value.code == "NOISE_NOT_CALIBRATED"

    evidence["noise"]["n_runs"] = 11
    validate_evidence(evidence)

    evidence["noise"]["profiles"][0]["T_low"] = 0.2
    with pytest.raises(ContractError) as caught:
        validate_evidence(evidence)
    assert caught.value.code == "INVALID_NOISE_INTERVAL"


def test_six_criterion_results_never_aggregate_non_pass_to_pass():
    for result in CRITERION_RESULTS:
        assert aggregate_criteria([result]) == result
    assert aggregate_criteria(["pass", "pass"]) == "pass"
    for non_pass in CRITERION_RESULTS:
        if non_pass == "pass":
            continue
        assert aggregate_criteria(["pass", non_pass]) != "pass"
    assert aggregate_criteria(["waived", "within_noise"]) == "within_noise"
    assert aggregate_criteria(["pass", "unevaluated", "error"]) == "error"
    assert aggregate_criteria([]) == "error"
    with pytest.raises(ContractError) as caught:
        aggregate_criteria(["green"])
    assert caught.value.code == "INVALID_CRITERION_RESULT"


def test_self_contained_html_rejects_external_dependencies_and_accepts_inline():
    valid = (
        "<!doctype html><html><head><style>"
        "body{background:url(data:image/png;base64,AA==)}"
        "</style></head><body><img src=\"data:image/png;base64,AA==\">"
        "<a href=\"#claim\">claim</a></body></html>"
    )
    validate_self_contained_html(valid)
    invalid_documents = [
        '<html><head><script src="https://cdn.example/x.js"></script></head></html>',
        '<html><head><link rel="stylesheet" href="style.css"></head></html>',
        "<html><head><style>@import 'theme.css';</style></head></html>",
        "<html><body><img src=\"/assets/logo.png\"></body></html>",
    ]
    for html in invalid_documents:
        with pytest.raises(ContractError) as caught:
            validate_self_contained_html(html)
        assert caught.value.code == "NON_SELF_CONTAINED_HTML"


def test_offline_bundle_round_trip_and_tamper_detection(tmp_path):
    evidence = load_evidence()
    html = "<!doctype html><html><body><h1>Evidence</h1></body></html>"
    html_bytes = html.encode("utf-8")
    (tmp_path / "index.html").write_bytes(html_bytes)
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports/drc.txt").write_text("DRC 0\n", encoding="utf-8")
    checksum_text = build_checksum_manifest(
        {"index.html": html_bytes, "reports/drc.txt": "DRC 0\n"}
    )
    checksum_bytes = checksum_text.encode("utf-8")
    (tmp_path / "SHA256SUMS").write_bytes(checksum_bytes)
    evidence["bundle"]["index_html"]["sha256"] = sha256_bytes(html_bytes)
    evidence["bundle"]["checksum_manifest"]["sha256"] = sha256_bytes(checksum_bytes)
    evidence_bytes = json.dumps(evidence, ensure_ascii=False, indent=2).encode("utf-8")
    (tmp_path / "evidence.json").write_bytes(evidence_bytes)

    verify_bundle_files(tmp_path, evidence)

    (tmp_path / "reports/drc.txt").write_text("DRC 1\n", encoding="utf-8")
    with pytest.raises(ContractError) as caught:
        verify_bundle_files(tmp_path, evidence)
    assert caught.value.code == "INVALID_CHECKSUM_MANIFEST"

    (tmp_path / "reports/drc.txt").write_text("DRC 0\n", encoding="utf-8")
    (tmp_path / "unlisted.txt").write_text("uncovered", encoding="utf-8")
    with pytest.raises(ContractError) as caught:
        verify_bundle_files(tmp_path, evidence)
    assert caught.value.code == "INVALID_CHECKSUM_MANIFEST"
    assert caught.value.detail["uncovered"] == ["unlisted.txt"]
