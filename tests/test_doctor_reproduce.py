"""Doctor drift checks, reproduce levels, and CLI integration tests."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest

from orchestrator.contracts import compute_manifest_digest
from osw import cli
from osw.doctor import (
    EnvironmentSnapshot,
    SystemProbe,
    compare_manifest_environment,
    tree_digest,
)
from osw.reproduce import (
    assess_self_evidence,
    evaluate_reproducibility,
    metric_snapshot,
)

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "orchestrator/golden/manifest.golden.json"
EVIDENCE = ROOT / "orchestrator/golden/evidence.golden.json"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def matching_snapshot(manifest: dict) -> EnvironmentSnapshot:
    snapshot = manifest["input_snapshot"]
    environment = snapshot["environment"]
    return EnvironmentSnapshot(
        runtime="docker",
        images={
            tool["name"]: tool["image_digest"] for tool in snapshot["tools"]
        },
        pdk_id=snapshot["pdk"]["id"],
        pdk_digest=snapshot["pdk"]["digest"],
        threads=environment["threads"],
        cpu_arch=environment["cpu_arch"],
        build=environment["build"],
    )


def test_doctor_passes_matching_environment_and_blocks_each_drift():
    manifest = load_json(MANIFEST)
    matching = compare_manifest_environment(manifest, matching_snapshot(manifest))
    assert matching.blocked is False
    assert {check.name for check in matching.checks} == {
        "runtime",
        "build",
        "pdk_id",
        "pdk_digest",
        "image:librelane",
        "threads",
        "cpu_arch",
    }

    mutations = {
        "pdk_digest": {"pdk_digest": "drifted"},
        "image:librelane": {"images": {"librelane": "sha256:drifted"}},
        "threads": {"threads": 8},
        "cpu_arch": {"cpu_arch": "aarch64"},
        "build": {"build": "native"},
        "runtime": {"runtime": None, "build": "container"},
    }
    for check_name, change in mutations.items():
        snapshot = matching_snapshot(manifest)
        changed = {
            "runtime": snapshot.runtime,
            "images": snapshot.images,
            "pdk_id": snapshot.pdk_id,
            "pdk_digest": snapshot.pdk_digest,
            "threads": snapshot.threads,
            "cpu_arch": snapshot.cpu_arch,
            "build": snapshot.build,
        }
        changed.update(change)
        if check_name == "runtime":
            changed["build"] = "native"
        report = compare_manifest_environment(manifest, EnvironmentSnapshot(**changed))
        assert report.blocked is True
        failed = {check.name for check in report.checks if not check.ok}
        assert check_name in failed


def test_tree_digest_is_deterministic_and_content_sensitive(tmp_path):
    root = tmp_path / "pdk"
    (root / "cells").mkdir(parents=True)
    (root / "cells/a.lib").write_text("A\n", encoding="utf-8")
    first = tree_digest(root)
    assert tree_digest(root) == first
    (root / "cells/a.lib").write_text("B\n", encoding="utf-8")
    assert tree_digest(root) != first


def test_system_probe_snapshot_uses_injected_probes(monkeypatch, tmp_path):
    manifest = load_json(MANIFEST)
    pdk = tmp_path / "sky130a"
    pdk.mkdir()
    (pdk / "tech.lef").write_text("MACRO\n", encoding="utf-8")
    manifest["input_snapshot"]["pdk"]["digest"] = tree_digest(pdk)
    manifest["manifest_digest"] = compute_manifest_digest(manifest)
    probe = SystemProbe(pdk_root=tmp_path, threads=1)
    monkeypatch.setattr(probe, "_runtime_name", lambda: "docker")
    monkeypatch.setattr(probe, "_inspect_image", lambda ref: "sha256:golden")
    snapshot = probe.snapshot(manifest)
    assert snapshot.runtime == "docker"
    assert snapshot.images == {"librelane": "sha256:golden"}
    assert snapshot.pdk_id == "sky130a"
    assert snapshot.pdk_digest == tree_digest(pdk)
    assert snapshot.threads == 1
    assert snapshot.build == "container"


def test_reproduce_r1_and_r2_verdicts():
    manifest = load_json(MANIFEST)
    doctor = compare_manifest_environment(manifest, matching_snapshot(manifest))
    original = {"area_um2": 1234.5, "wns_ns": 0.125, "drc_violations": 0}
    metrics = {
        "area_um2": {"value": 1234.5},
        "wns_ns": {"value": 0.125},
        "drc_violations": {"value": 0},
    }
    assert metric_snapshot(metrics) == {
        "area_um2": 1234.5,
        "wns_ns": 0.125,
        "drc_violations": 0,
        "lvs_match": None,
        "instance_count": None,
    }
    result = evaluate_reproducibility(
        manifest,
        reproduced_manifest=manifest,
        original_metrics=original,
        reproduced_metrics=original,
        doctor_report=doctor,
    )
    assert result["r1"]["status"] == "pass"
    assert result["r2"]["status"] == "pass"
    assert result["r3"]["status"] == "unevaluated"
    assert result["r4"]["status"] == "observed"
    assert "not promised" in result["r4"]["reason"]
    assert result["blocking"] is False

    changed = deepcopy(manifest)
    changed["input_snapshot"]["resolved_config"]["threads"] = 4
    changed["manifest_digest"] = compute_manifest_digest(changed)
    failed_manifest = evaluate_reproducibility(
        manifest, reproduced_manifest=changed, doctor_report=doctor
    )
    assert failed_manifest["r1"]["status"] == "fail"
    assert failed_manifest["blocking"] is True

    drift = compare_manifest_environment(
        manifest,
        EnvironmentSnapshot(
            runtime="docker",
            images={"librelane": "sha256:golden"},
            pdk_id="sky130a",
            pdk_digest="drifted",
            threads=1,
            cpu_arch="x86_64",
            build="container",
        ),
    )
    assert evaluate_reproducibility(manifest, doctor_report=drift)["r1"]["status"] == "fail"

    bad_metrics = {**original, "wns_ns": 0.126}
    failed_metrics = evaluate_reproducibility(
        manifest,
        original_metrics=original,
        reproduced_metrics=bad_metrics,
        doctor_report=doctor,
    )
    assert failed_metrics["r2"]["status"] == "fail"
    assert failed_metrics["r2"]["mismatches"]["wns_ns"]["reproduced"] == 0.126

    missing = evaluate_reproducibility(
        manifest,
        original_metrics=original,
        reproduced_metrics={"area_um2": 1234.5},
        doctor_report=doctor,
    )
    assert missing["r2"]["status"] == "unevaluated"


def test_reproduce_r3_requires_calibrated_t_and_r4_is_observation_only():
    manifest = load_json(MANIFEST)
    snapshot = matching_snapshot(manifest)
    assert evaluate_reproducibility(manifest, doctor_report=compare_manifest_environment(manifest, snapshot))["r3"]["status"] == "unevaluated"
    profile = {
        "n_runs": 10,
        "profiles": {"wns_ns": {"T_low": -0.1, "T_high": 0.1}},
    }
    assert evaluate_reproducibility(manifest, r3_profile=profile)["r3"]["status"] == "unevaluated"
    profile["n_runs"] = 11
    passed = evaluate_reproducibility(
        manifest,
        r3_profile=profile,
        r3_observations={"wns_ns": [0.0, 0.05, -0.04]},
    )
    assert passed["r3"]["status"] == "pass"
    outside = evaluate_reproducibility(
        manifest,
        r3_profile=profile,
        r3_observations={"wns_ns": [0.2]},
    )
    assert outside["r3"]["status"] == "fail"

    observed = evaluate_reproducibility(manifest, byte_hashes=["a", "a", "b"])
    assert observed["r4"]["status"] == "observed"
    assert observed["r4"]["agreement_rate"] == pytest.approx(2 / 3)


def test_self_evidence_levels_are_not_promoted_without_conditions():
    evidence = load_json(EVIDENCE)
    s0 = assess_self_evidence(
        None, has_events=False, has_provenance=False, r3={"status": "unevaluated"}, externally_reproduced=False
    )
    assert s0["level"] == "S0"
    s1 = assess_self_evidence(
        evidence, has_events=False, has_provenance=False, r3={"status": "unevaluated"}, externally_reproduced=False
    )
    assert s1["level"] == "S1"
    s2 = assess_self_evidence(
        evidence, has_events=True, has_provenance=True, r3={"status": "unevaluated"}, externally_reproduced=False
    )
    assert s2["level"] == "S2"
    still_s2 = assess_self_evidence(
        evidence, has_events=True, has_provenance=True, r3={"status": "pass"}, externally_reproduced=False
    )
    assert still_s2["level"] == "S2"
    s3 = assess_self_evidence(
        evidence, has_events=True, has_provenance=True, r3={"status": "pass"}, externally_reproduced=True
    )
    assert s3["level"] == "S3"


def test_cli_doctor_and_reproduce_emit_json(monkeypatch, capsys, tmp_path):
    manifest = load_json(MANIFEST)
    manifest_path = tmp_path / "run_manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    original_path = tmp_path / "original.json"
    reproduced_path = tmp_path / "reproduced.json"
    metrics = {"area_um2": 1234.5, "wns_ns": 0.125, "drc_violations": 0}
    original_path.write_text(json.dumps(metrics), encoding="utf-8")
    reproduced_path.write_text(json.dumps(metrics), encoding="utf-8")

    class FakeProbe:
        def __init__(self, **_kwargs):
            pass

        def snapshot(self, current_manifest):
            return matching_snapshot(current_manifest)

    monkeypatch.setattr(cli, "SystemProbe", FakeProbe)
    assert cli.main(["doctor", str(manifest_path), "--json"]) == 0
    doctor_output = json.loads(capsys.readouterr().out)
    assert doctor_output["blocked"] is False

    assert (
        cli.main(
            [
                "reproduce",
                "run-golden-001",
                "--manifest",
                str(manifest_path),
                "--original-metrics",
                str(original_path),
                "--reproduced-metrics",
                str(reproduced_path),
                "--db",
                str(tmp_path / "missing.sqlite3"),
                "--json",
            ]
        )
        == 0
    )
    reproduce_output = json.loads(capsys.readouterr().out)
    assert reproduce_output["r1"]["status"] == "pass"
    assert reproduce_output["r2"]["status"] == "pass"
    assert reproduce_output["r4"]["status"] == "observed"
