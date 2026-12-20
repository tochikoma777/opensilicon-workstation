"""Run two same-condition M0 flows, emit R2 result, evidence bundles, and daily summary."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from ci.m0_pipeline import run_pair


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.run_daily_r2")
    parser.add_argument("--base", required=True)
    parser.add_argument("--pdk-root", default="pdk")
    parser.add_argument("--db", default="runs/events.sqlite3")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--summary", default="evidence/daily-summary.json")
    parser.add_argument("--github-output")
    parser.add_argument("--reuse-existing", action="store_true")
    args = parser.parse_args(argv)
    result = run_pair(
        base=args.base,
        pdk_root=Path(args.pdk_root).resolve(),
        db_path=Path(args.db),
        threads=args.threads,
        reuse_existing=args.reuse_existing,
    )
    summary = {
        "base": args.base,
        "reproducibility": result["reproducibility"],
        "runs": {},
    }
    github_lines: list[str] = []
    for index, (run_id, item) in enumerate(result["runs"].items(), start=1):
        bundle = item["bundle"]
        repro = item["reproducibility"]
        summary["runs"][run_id] = {
            "bundle_dir": bundle["bundle_dir"],
            "bundle_id": bundle["bundle_id"],
            "artifact_name": bundle["artifact_name"],
            "r1": repro["r1"]["status"],
            "r2": repro["r2"]["status"],
            "r3": repro["r3"]["status"],
            "r4": repro["r4"]["status"],
            "self_evidence_level": repro["self_evidence_level"]["level"],
            "metrics": item["metrics"],
        }
        namespace = f"run{index}"
        github_lines.extend(
            [
                f"artifact_name_{index}={bundle['artifact_name']}",
                f"run_id_{index}={run_id}",
                f"bundle_dir_{index}={Path(bundle['bundle_dir']).relative_to(Path.cwd())}",
            ]
        )
    summary_path = Path(args.summary)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if args.github_output:
        with Path(args.github_output).open("a", encoding="utf-8") as handle:
            handle.write("\n".join(github_lines) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
