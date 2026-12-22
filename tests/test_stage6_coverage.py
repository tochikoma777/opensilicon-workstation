"""Stage 6 coverage helper: summary math and V1 integration."""

from __future__ import annotations

from pathlib import Path

from ci.run_coverage import summarize_coverage
from ci.v_checks import evaluate_v_checks

ROOT = Path(__file__).resolve().parents[1]


def test_summarize_coverage_combines_lines_and_branches():
    data = {
        "totals": {
            "num_statements": 10,
            "covered_lines": 8,
            "num_branches": 10,
            "covered_branches": 6,
        }
    }
    summary = summarize_coverage(data, threshold=70.0)
    metric = summary["coverage_line_cond"]
    assert metric["line_percent"] == 80.0
    assert metric["branch_percent"] == 60.0
    assert metric["combined_percent"] == 70.0
    assert summary["meets_threshold"] is True


def test_summarize_coverage_marks_below_threshold():
    data = {
        "totals": {
            "num_statements": 10,
            "covered_lines": 5,
            "num_branches": 0,
            "covered_branches": 0,
        }
    }
    summary = summarize_coverage(data, threshold=90.0)
    assert summary["coverage_line_cond"]["combined_percent"] == 50.0
    assert summary["meets_threshold"] is False


def test_v1_does_not_pass_while_klayout_lvs_or_pad_ring_missing(tmp_path):
    report = evaluate_v_checks(ROOT, evidence_dir=tmp_path / "empty-evidence")
    assert report["checks"]["V1"]["status"] == "not_passed"
    assert report["checks"]["V1"]["reasons"]
