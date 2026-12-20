"""R2 same-condition double-run sentinel; R4 is observation only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

from osw.reproduce import R2_METRICS, metric_snapshot


def _file_sha256(path: Path) -> str:
    from hashlib import sha256

    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compare_r2(
    original: Mapping[str, Any], reproduced: Mapping[str, Any]
) -> dict[str, Any]:
    left = metric_snapshot(original)
    right = metric_snapshot(reproduced)
    missing = [
        metric
        for metric in R2_METRICS
        if left.get(metric) is None or right.get(metric) is None
    ]
    if missing:
        return {
            "status": "unevaluated",
            "reason": "required R2 metrics missing",
            "missing": missing,
        }
    mismatches = {
        metric: {"original": left[metric], "reproduced": right[metric]}
        for metric in R2_METRICS
        if left[metric] != right[metric]
    }
    if mismatches:
        return {
            "status": "fail",
            "reason": "same-condition metrics differ",
            "mismatches": mismatches,
        }
    return {
        "status": "pass",
        "reason": "area, WNS, and DRC count match item by item",
        "metrics": {metric: left[metric] for metric in R2_METRICS},
    }


def build_sentinel_report(
    original: Mapping[str, Any],
    reproduced: Mapping[str, Any],
    *,
    gds_original: Path | None = None,
    gds_reproduced: Path | None = None,
) -> dict[str, Any]:
    r2 = compare_r2(original, reproduced)
    observation: dict[str, Any] = {
        "status": "observed",
        "equal": None,
        "original_sha256": None,
        "reproduced_sha256": None,
        "note": "R4 only observes raw GDS sha256 agreement; byte-level reproducibility is not promised",
    }
    if gds_original is not None and gds_reproduced is not None:
        original_hash = _file_sha256(gds_original)
        reproduced_hash = _file_sha256(gds_reproduced)
        observation.update(
            {
                "equal": original_hash == reproduced_hash,
                "original_sha256": original_hash,
                "reproduced_sha256": reproduced_hash,
            }
        )
    return {
        "status": r2["status"],
        "r2": r2,
        "r3": {
            "status": "not_evaluated",
            "reason": "M0 O8 defers T calibration/adoption to M2; V3 is not passed",
        },
        "r4_observation": observation,
        "t_calibrated": False,
        "v3": "not_passed",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.r2_sentinel")
    parser.add_argument("--original", required=True)
    parser.add_argument("--reproduced", required=True)
    parser.add_argument("--gds-original")
    parser.add_argument("--gds-reproduced")
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    original = json.loads(Path(args.original).read_text(encoding="utf-8"))
    reproduced = json.loads(Path(args.reproduced).read_text(encoding="utf-8"))
    report = build_sentinel_report(
        original,
        reproduced,
        gds_original=Path(args.gds_original) if args.gds_original else None,
        gds_reproduced=Path(args.gds_reproduced) if args.gds_reproduced else None,
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0 if report["r2"]["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
