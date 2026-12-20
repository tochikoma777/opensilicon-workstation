"""CLI wrapper for the minimal M0 noise-spread script."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from ci.noise import calibrate_noise


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.calibrate_noise")
    parser.add_argument("--design", required=True)
    parser.add_argument("--pdk", required=True)
    parser.add_argument("--seed-set-ref", default="paired-reference")
    parser.add_argument("--output")
    parser.add_argument("inputs", nargs="+")
    args = parser.parse_args(argv)
    runs = [_load(Path(path)) for path in args.inputs]
    report = calibrate_noise(
        runs,
        design_id=args.design,
        pdk_id=args.pdk,
        seed_set_ref=args.seed_set_ref,
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
