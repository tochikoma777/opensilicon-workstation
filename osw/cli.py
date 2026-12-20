"""Command-line entry point for OpenSilicon Workstation."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any, Sequence

from orchestrator.contracts import ContractError
from orchestrator.event_store import EventStore
from osw.doctor import SystemProbe, compare_manifest_environment
from osw.reproduce import evaluate_reproducibility


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _first_existing(paths: Sequence[Path | None]) -> Path | None:
    for path in paths:
        if path is not None and path.is_file():
            return path
    return None


def _first_matching(paths: Sequence[Path]) -> Path | None:
    return paths[0] if paths else None


def _finds_run_root(run_id: str) -> Path | None:
    runs = Path("runs")
    if not runs.is_dir():
        return None
    for candidate in sorted(runs.rglob(run_id)):
        if candidate.is_dir():
            return candidate
    return None


def _doctor(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    try:
        manifest = _load_json(manifest_path)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"osw doctor: cannot read manifest: {exc}", file=sys.stderr)
        return 2
    pdk_root = args.pdk_root
    if pdk_root is None:
        pdk_root = os.environ.get("OSW_PDK_ROOT")
    if pdk_root is None and Path("pdk").is_dir():
        pdk_root = "pdk"
    probe = SystemProbe(
        pdk_root=pdk_root,
        threads=args.threads,
    )
    try:
        report = compare_manifest_environment(manifest, probe.snapshot(manifest))
    except ContractError as exc:
        print(json.dumps(exc.as_dict(), ensure_ascii=False, indent=2), file=sys.stderr)
        return 2
    payload = report.to_dict()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"osw doctor: {'BLOCKED' if report.blocked else 'PASS'}")
        for check in report.checks:
            state = "OK" if check.ok else "DRIFT"
            print(
                f"  [{state}] {check.name}: expected={check.expected!r} actual={check.actual!r}"
            )
    return 1 if report.blocked else 0


def _load_run_manifest(run_id: str, args: argparse.Namespace) -> dict[str, Any]:
    if args.manifest:
        return _load_json(Path(args.manifest))
    fallback = _first_existing(
        [
            Path("runs") / run_id / "run_manifest.json",
            Path("runs") / run_id / "manifest.json",
        ]
    )
    if fallback is not None:
        return _load_json(fallback)
    db_path = Path(args.db)
    if not db_path.is_file():
        raise FileNotFoundError(f"no manifest for {run_id} and event DB {db_path} does not exist")
    with EventStore(db_path) as store:
        for event in store.list_events(run_id):
            if event["type"] == "RunRequested" and isinstance(
                event["payload"].get("manifest"), dict
            ):
                return event["payload"]["manifest"]
    raise FileNotFoundError(f"RunRequested manifest not found for {run_id}")


def _reproduce(args: argparse.Namespace) -> int:
    run_id = args.run_id
    try:
        manifest = _load_run_manifest(run_id, args)
    except (OSError, json.JSONDecodeError, ContractError) as exc:
        print(f"osw reproduce: cannot load manifest: {exc}", file=sys.stderr)
        return 2
    run_root = _finds_run_root(run_id)
    evidence_dir = _first_matching(
        sorted(Path("evidence").glob(f"{run_id}-*/evidence.json"))
    )
    original_path = Path(args.original_metrics) if args.original_metrics else _first_existing(
        [
            run_root / "original/metrics.json",
            run_root / "metrics.json",
            run_root / "evidence/metrics.json",
            evidence_dir.parent / "metrics.json" if evidence_dir else None,
        ]
        + (list(run_root.rglob("final/metrics.json")) if run_root else []),
    )
    reproduced_path = (
        Path(args.reproduced_metrics)
        if args.reproduced_metrics
        else _first_existing(
            [run_root / "reproduced/metrics.json"] if run_root else []
        )
    )
    evidence_path = Path(args.evidence) if args.evidence else _first_existing(
        ([evidence_dir] if evidence_dir else [])
        + ([run_root / "evidence.json"] if run_root else [])
    )
    provenance_path = Path(args.provenance) if args.provenance else _first_existing(
        (
            sorted(Path("evidence").glob(f"{run_id}-*/provenance.json"))[:1]
            + ([run_root / "provenance.json"] if run_root else [])
        )
    )
    original_metrics = _load_json(original_path) if original_path else None
    reproduced_metrics = _load_json(reproduced_path) if reproduced_path else None
    evidence = _load_json(evidence_path) if evidence_path else None

    pdk_root = args.pdk_root
    if pdk_root is None:
        pdk_root = os.environ.get("OSW_PDK_ROOT")
    if pdk_root is None and Path("pdk").is_dir():
        pdk_root = "pdk"
    try:
        report = compare_manifest_environment(
            manifest,
            SystemProbe(pdk_root=pdk_root, threads=args.threads).snapshot(manifest),
        )
    except ContractError as exc:
        print(json.dumps(exc.as_dict(), ensure_ascii=False, indent=2), file=sys.stderr)
        return 2
    db_path = Path(args.db)
    has_events = False
    if db_path.is_file():
        try:
            with EventStore(db_path) as store:
                has_events = bool(store.list_events(run_id))
        except Exception:
            has_events = False
    result = evaluate_reproducibility(
        manifest,
        original_metrics=original_metrics,
        reproduced_metrics=reproduced_metrics,
        doctor_report=report,
        evidence=evidence,
        has_events=has_events,
        has_provenance=provenance_path is not None,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"osw reproduce {run_id}")
        print(f"  R1={result['r1']['status']} ({result['r1']['reason']})")
        print(f"  R2={result['r2']['status']} ({result['r2']['reason']})")
        print(f"  R3={result['r3']['status']} ({result['r3']['reason']})")
        print(
            f"  R4={result['r4']['status']} (observed only; not a promise)"
        )
        print(
            "  self_evidence={} {}".format(
                result["self_evidence_level"]["level"],
                result["self_evidence_level"]["basis"],
            )
        )
    return 1 if result["blocking"] else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="osw")
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser(
        "doctor", help="Compare a RunManifest with the actual environment"
    )
    doctor.add_argument("manifest", nargs="?", default="run_manifest.json")
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--pdk-root")
    doctor.add_argument("--threads", type=int)
    doctor.set_defaults(func=_doctor)

    reproduce = subparsers.add_parser(
        "reproduce", help="Report R1-R4 and S0-S3 without overclaiming R4"
    )
    reproduce.add_argument("run_id")
    reproduce.add_argument("--manifest")
    reproduce.add_argument("--db", default="runs/events.sqlite3")
    reproduce.add_argument("--original-metrics")
    reproduce.add_argument("--reproduced-metrics")
    reproduce.add_argument("--evidence")
    reproduce.add_argument("--provenance")
    reproduce.add_argument("--pdk-root")
    reproduce.add_argument("--threads", type=int)
    reproduce.add_argument("--json", action="store_true")
    reproduce.set_defaults(func=_reproduce)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
