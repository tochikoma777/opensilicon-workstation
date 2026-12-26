"""CI evidence bundle generation, immutability, and offline verification."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest

from ci.evidence import bundle_artifact_name, write_evidence_bundle
from ci.offline_bundle import verify_evidence_bundle
from orchestrator.contracts import (
    ContractError,
    validate_evidence,
    validate_self_contained_html,
    verify_bundle_files,
)
from osw.reproduce import evaluate_reproducibility

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "orchestrator/golden/manifest.golden.json"
EVIDENCE = ROOT / "orchestrator/golden/evidence.golden.json"


def load_inputs() -> tuple[dict, dict, dict, dict]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    metrics = {
        "area_um2": 1234.5,
        "wns_ns": 0.125,
        "drc_violations": 0,
        "lvs_match": True,
        "instance_count": 42,
    }
    provenance = {
        "run_id": manifest["run_id"],
        "manifest_digest": manifest["manifest_digest"],
        "builder": "test-fixture",
        "inputs": [{"uri": "demo/uart_apb/spec.md", "sha256": "a" * 64}],
    }
    reproducibility = evaluate_reproducibility(
        manifest,
        reproduced_manifest=manifest,
        original_metrics=metrics,
        reproduced_metrics=metrics,
        byte_hashes=["gds-hash-a", "gds-hash-b"],
    )
    return manifest, evidence, metrics, provenance, reproducibility


def test_bundle_generation_is_self_contained_and_verifiable(tmp_path):
    manifest, evidence, metrics, provenance, reproducibility = load_inputs()
    result = write_evidence_bundle(
        manifest,
        evidence,
        metrics=metrics,
        provenance=provenance,
        reproducibility=reproducibility,
        output_root=tmp_path / "evidence",
    )
    bundle_dir = Path(result["bundle_dir"])
    assert bundle_dir.name == f"{manifest['run_id']}-{manifest['manifest_digest']}"
    assert result["artifact_name"] == bundle_artifact_name(
        manifest["run_id"], manifest["manifest_digest"]
    )
    assert set(result["files"]) == {
        "evidence.json",
        "manifest.json",
        "metrics.json",
        "provenance.json",
        "reproducibility.json",
        "index.html",
        "SHA256SUMS",
    }
    for name in result["files"]:
        assert (bundle_dir / name).is_file()
        assert (bundle_dir / name).stat().st_size > 0
    document = json.loads((bundle_dir / "evidence.json").read_text(encoding="utf-8"))
    validate_evidence(document, manifest=manifest)
    verify_bundle_files(bundle_dir, document)
    verified = verify_evidence_bundle(bundle_dir)
    assert verified["status"] == "pass", verified["issues"]
    tampered_document = deepcopy(document)
    tampered_document["run_id"] = "tampered-run"
    tampered_document["claims"] = []
    (bundle_dir / "evidence.json").write_text(
        json.dumps(tampered_document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tampered_report = verify_evidence_bundle(bundle_dir)
    assert tampered_report["status"] == "fail"
    assert any("invalid" in issue or "inconsistent" in issue for issue in tampered_report["issues"])
    (bundle_dir / "evidence.json").write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    html = (bundle_dir / "index.html").read_text(encoding="utf-8")
    validate_self_contained_html(html)
    assert manifest["run_id"] in html
    assert "R4" in html
    assert "Golden case is structurally valid" in html
    assert "http://" not in html and "https://" not in html
    checksums = (bundle_dir / "SHA256SUMS").read_text(encoding="utf-8")
    assert "evidence.json" not in checksums
    assert "index.html" in checksums


def test_bundle_refuses_to_overwrite_history(tmp_path):
    manifest, evidence, metrics, provenance, reproducibility = load_inputs()
    write_evidence_bundle(
        manifest,
        evidence,
        metrics=metrics,
        provenance=provenance,
        reproducibility=reproducibility,
        output_root=tmp_path / "evidence",
    )
    with pytest.raises(FileExistsError):
        write_evidence_bundle(
            manifest,
            evidence,
            metrics=metrics,
            provenance=provenance,
            reproducibility=reproducibility,
            output_root=tmp_path / "evidence",
        )


def test_bundle_rejects_tampered_files_and_invalid_inputs(tmp_path):
    manifest, evidence, metrics, provenance, reproducibility = load_inputs()
    result = write_evidence_bundle(
        manifest,
        evidence,
        metrics=metrics,
        provenance=provenance,
        reproducibility=reproducibility,
        output_root=tmp_path / "evidence",
    )
    bundle_dir = Path(result["bundle_dir"])
    document = json.loads((bundle_dir / "evidence.json").read_text(encoding="utf-8"))
    (bundle_dir / "metrics.json").write_text('{"tampered": true}\n', encoding="utf-8")
    with pytest.raises(ContractError):
        verify_bundle_files(bundle_dir, document)

    bad_provenance = deepcopy(provenance)
    bad_provenance["run_id"] = "other-run"
    with pytest.raises(ContractError) as caught:
        write_evidence_bundle(
            manifest,
            evidence,
            metrics=metrics,
            provenance=bad_provenance,
            reproducibility=reproducibility,
            output_root=tmp_path / "bad",
        )
    assert caught.value.code == "PROVENANCE_MISMATCH"

    bad_repro = deepcopy(reproducibility)
    bad_repro["r4"]["status"] = "pass"
    with pytest.raises(ContractError) as caught:
        write_evidence_bundle(
            manifest,
            evidence,
            metrics=metrics,
            provenance=provenance,
            reproducibility=bad_repro,
            output_root=tmp_path / "bad-r4",
        )
    assert caught.value.code == "INVALID_REPRODUCIBILITY"

    with pytest.raises(ContractError) as caught:
        write_evidence_bundle(
            manifest,
            evidence,
            metrics=metrics,
            provenance=provenance,
            reproducibility=reproducibility,
            output_root=tmp_path / "escape",
            revision_digest="../escape",
        )
    assert caught.value.code == "UNSAFE_BUNDLE_NAME"
