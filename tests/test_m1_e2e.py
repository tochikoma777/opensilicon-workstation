"""Minimal M1 end-to-end pipeline, evidence, and evaluation honesty tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ci.evaluate_formal import run_evaluation as run_formal_evaluation
from ci.evaluate_local_llm import run_evaluation as run_llm_evaluation
from ci.run_m1_evidence import run_evidence
from web.backend.app import create_app


def test_m1_evidence_pipeline_is_end_to_end_and_replayable(tmp_path):
    db_path = tmp_path / "events.sqlite3"
    workspace = tmp_path / "workspace"
    output_dir = tmp_path / "evidence"
    summary = run_evidence(
        run_id="m1-e2e",
        db_path=db_path,
        workspace=workspace,
        output_dir=output_dir,
    )
    assert summary["events_non_empty"] is True
    assert summary["event_count"] > 5
    for event_type in (
        "RunRequested",
        "RunStarted",
        "StageExecutionIntent",
        "AgentContextBuilt",
        "ContextTrimmed",
        "SchemaValidated",
        "ModelInvoked",
        "StageExecutionResult",
        "GateOpened",
        "ReviewCommented",
        "ApprovalGranted",
    ):
        assert event_type in summary["event_types"]
    assert summary["input_mapping"]["s0_mode"] == "validate_degraded"
    assert summary["input_mapping"]["s1_mode"] == "review"
    assert summary["input_mapping"]["user_source_readonly"] is True
    assert summary["source_unchanged"] is True
    assert summary["flow_summary"]["s0_status"] == "SUCCEEDED"
    assert summary["flow_summary"]["g1_status"] == "SUCCEEDED"
    assert summary["review_summary"]["annotation_count"] == 1
    assert summary["review_summary"]["directive_count"] == 1
    assert summary["review_summary"]["unanswered_directives"] == []
    assert summary["agent_summary"]["invocation_count"] == 1
    assert summary["agent_summary"]["succeeded_count"] == 1
    assert summary["agent_summary"]["total_tokens"] > 0
    for name in (
        "evidence.json",
        "input_mapping.json",
        "flow.json",
        "review.json",
        "agent_activity.json",
        "events.json",
        "spec_review.json",
    ):
        path = output_dir / name
        assert path.is_file() and path.stat().st_size > 0
    spec_output = json.loads((output_dir / "spec_review.json").read_text())
    assert spec_output["agent"] == "SpecReview"
    assert spec_output["user_source_modified"] is False

    with TestClient(create_app(db_path)) as client:
        flow = client.get("/api/v1/runs/m1-e2e/flow").json()
        mapping = client.get("/api/v1/runs/m1-e2e/input-mapping").json()
        review = client.get("/api/v1/runs/m1-e2e/review").json()
        agent = client.get("/api/v1/runs/m1-e2e/agent").json()
    assert flow["s0_mode"] == "validate_degraded"
    assert mapping["configured"] is True
    assert review["pairs"][0]["answered"] is True
    assert agent["summary"]["total_tokens"] == summary["agent_summary"]["total_tokens"]

    with pytest.raises(FileExistsError):
        run_evidence(
            run_id="m1-e2e-2",
            db_path=db_path,
            workspace=workspace,
            output_dir=output_dir,
        )


def test_local_llm_eval_fixture_is_labeled_not_llm(tmp_path):
    output = tmp_path / "fixture-eval.json"
    report = run_llm_evaluation(
        provider_name="fixture",
        model=None,
        host="http://127.0.0.1:11434",
        temperature=0.0,
        seed=0,
        output=output,
    )
    assert output.is_file()
    assert report["status"] == "ok"
    assert report["provider"] == "fixture"
    assert report["provider_kind"] == "fixture_not_llm"
    assert "不是 LLM" in report["boundary"]
    assert len(report["samples"]) == 2
    for sample in report["samples"]:
        assert sample["status"] == "succeeded"
        assert sample["output"] is not None
        invocation = sample["invocation"]
        assert invocation["provider"] == "fixture"
        assert invocation["prompt_tokens"] > 0
        assert invocation["cost_est"] == 0.0
    feedback_sample = report["samples"][1]
    assert feedback_sample["output"]["responses"][0]["annotation_id"] == "cmt-eval-1"
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["command"]
    assert saved["temperature"] == 0.0 and saved["seed"] == 0


def test_local_llm_eval_unavailable_records_reason_without_fabrication(tmp_path):
    output = tmp_path / "ollama-eval.json"
    report = run_llm_evaluation(
        provider_name="ollama",
        model="missing-model",
        host="http://127.0.0.1:1",
        temperature=0.0,
        seed=0,
        output=output,
    )
    assert report["status"] == "unavailable"
    assert report["reason"]
    assert all(sample["status"] == "not_run" for sample in report["samples"])
    assert all(sample["output"] is None for sample in report["samples"])
    assert all(sample["invocation"] is None for sample in report["samples"])
    assert "未获得 + 原因" in report["boundary"]


def test_kepler_formal_evaluation_is_report_only_and_not_gate(tmp_path):
    output = tmp_path / "formal.json"
    report = run_formal_evaluation(output)
    assert output.is_file()
    assert report["hard_acceptance"] is False
    assert report["m0_m1_gate_impact"] == "none"
    assert report["decision"] in ("adopted", "not_adopted")
    assert report["decision_reason"]
    assert [item["name"] for item in report["tools_probed"]] == [
        "kepler-formal",
        "sby",
        "yosys",
    ]
    if not report["tools_probed"][0]["found"]:
        assert "未获得 + 原因" in report["decision_reason"]
        assert report["decision"] == "not_adopted"
