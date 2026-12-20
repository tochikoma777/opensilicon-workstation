"""LibreLane metrics, artifacts, and progress-anchor parsing."""

from __future__ import annotations

import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any, Iterable, Mapping, Sequence

from adapters.base import AdapterError

METRIC_ALIASES: dict[str, tuple[str, ...]] = {
    "area_um2": (
        "area_um2",
        "design__instance__area__stdcell",
        "design__area",
        "design__core__area",
        "design__die__area",
    ),
    "wns_ns": (
        "wns_ns",
        "timing__setup__ws",
        "timing__setup__wns",
        "timing__wns",
        "wns",
    ),
    "drc_violations": (
        "drc_violations",
        "manufacturing__drc__errors",
        "drc__violations",
        "drc__count",
        "drc_errors",
    ),
    "lvs_match": ("lvs_match", "manufacturing__lvs__match", "lvs__match"),
    "instance_count": (
        "instance_count",
        "design__instance__count__stdcell",
        "design__instance__count",
        "design__cells",
    ),
}
DRC_COUNT_KEYS = (
    "magic__drc_error__count",
    "klayout__drc_error__count",
    "route__antenna_violation__count",
    "antenna__violating__nets",
    "route__drc_errors",
    "manufacturing__drc__errors",
    "drc__violations",
)
LVS_COUNT_KEYS = (
    "design__lvs_error__count",
    "design__lvs_device_difference__count",
    "design__lvs_net_difference__count",
    "design__lvs_property_fail__count",
    "design__lvs_unmatched_device__count",
    "design__lvs_unmatched_net__count",
    "design__lvs_unmatched_pin__count",
)


def _sum_counts(raw: Mapping[str, Any], keys: Sequence[str]) -> int | None:
    lowered = {str(key).lower(): value for key, value in raw.items()}
    values: list[int] = []
    for key in keys:
        value = lowered.get(key.lower())
        if value is None:
            continue
        number = _as_int(value)
        if number is not None:
            values.append(number)
    return sum(values) if values else None


def parse_progress_lines(
    lines: Iterable[str], anchors: Sequence[str]
) -> dict[str, Any]:
    compiled = [(anchor, re.compile(anchor)) for anchor in anchors]
    matched: list[str] = []
    seen: set[str] = set()
    for line in lines:
        for anchor, pattern in compiled:
            if anchor not in seen and pattern.search(line):
                seen.add(anchor)
                matched.append(anchor)
    ordered = [anchor for anchor in anchors if anchor in seen]
    return {
        "matched": ordered,
        "last": ordered[-1] if ordered else None,
        "fraction": len(ordered) / len(anchors) if anchors else 0.0,
    }


def parse_progress(text: str, anchors: Sequence[str]) -> dict[str, Any]:
    return parse_progress_lines(text.splitlines(), anchors)


def scan_log_files(
    paths: Iterable[Path], *, text_chunks: Iterable[str] = (), anchors: Sequence[str]
) -> dict[str, Any]:
    compiled = [(anchor, re.compile(anchor)) for anchor in anchors]
    seen: set[str] = set()

    def consume(lines: Iterable[str]) -> None:
        for line in lines:
            for anchor, pattern in compiled:
                if anchor not in seen and pattern.search(line):
                    seen.add(anchor)

    for chunk in text_chunks:
        consume(chunk.splitlines())
    for path in paths:
        if path.is_file():
            consume(path.read_text(encoding="utf-8", errors="replace").splitlines())
    ordered = [anchor for anchor in anchors if anchor in seen]
    return {
        "matched": ordered,
        "last": ordered[-1] if ordered else None,
        "fraction": len(ordered) / len(anchors) if anchors else 0.0,
    }


def find_metrics_file(run_dir: Path) -> Path | None:
    candidates = (
        run_dir / "final/metrics.json",
        run_dir / "metrics.json",
        run_dir / "metrics.csv",
        run_dir / "final/metrics.csv",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    for candidate in sorted(run_dir.rglob("metrics.json")) + sorted(
        run_dir.rglob("metrics.csv")
    ):
        if candidate.is_file():
            return candidate
    return None


def _coerce_value(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip()
    lower = text.lower()
    if text == "":
        return None
    if lower in ("true", "false"):
        return lower == "true"
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    if text.startswith(("[", "{")):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
    return text


def _flatten(value: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, item in value.items():
        full_key = f"{prefix}__{key}" if prefix else str(key)
        if isinstance(item, Mapping):
            flat.update(_flatten(item, full_key))
        else:
            flat[full_key] = _coerce_value(item)
    return flat


def parse_metrics_file(path: Path) -> dict[str, Any]:
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AdapterError(f"Cannot parse metrics JSON {path}: {exc}") from exc
        if not isinstance(data, Mapping):
            raise AdapterError(f"Metrics JSON must be an object: {path}")
        return _flatten(data)
    try:
        rows = list(csv.reader(path.read_text(encoding="utf-8").splitlines()))
    except OSError as exc:
        raise AdapterError(f"Cannot read metrics CSV {path}: {exc}") from exc
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        return {}
    header = [cell.strip().lower() for cell in rows[0]]
    if len(rows) > 1 and "metric" in header and "value" in header:
        metric_idx = header.index("metric")
        value_idx = header.index("value")
        return {
            row[metric_idx].strip(): _coerce_value(row[value_idx])
            for row in rows[1:]
            if len(row) > max(metric_idx, value_idx)
        }
    if len(header) == 2 and header[0] in ("metric", "key", "name") and len(rows) > 1:
        return {row[0].strip(): _coerce_value(row[1]) for row in rows[1:] if len(row) >= 2}
    if len(rows) < 2:
        return {}
    return {
        header[index]: _coerce_value(rows[1][index])
        for index in range(min(len(header), len(rows[1])))
        if header[index]
    }


def _lookup(raw: Mapping[str, Any], aliases: Sequence[str]) -> Any:
    lowered = {str(key).lower(): value for key, value in raw.items()}
    for alias in aliases:
        if alias.lower() in lowered:
            return lowered[alias.lower()]
    for alias in aliases:
        suffix = f"__{alias.lower()}"
        for key, value in lowered.items():
            if key.endswith(suffix):
                return value
    return None


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int | None:
    number = _as_float(value)
    if number is None or not number.is_integer():
        return None
    return int(number)


def _as_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("match", "true", "pass", "yes", "1"):
            return True
        if lowered in ("mismatch", "false", "fail", "no", "0"):
            return False
    return None


def normalize_metrics(raw: Mapping[str, Any]) -> dict[str, Any]:
    drc = _sum_counts(raw, DRC_COUNT_KEYS)
    if drc is None:
        drc = _as_int(_lookup(raw, METRIC_ALIASES["drc_violations"]))
    lvs_errors = _sum_counts(raw, LVS_COUNT_KEYS)
    if lvs_errors is not None:
        lvs_match: bool | None = lvs_errors == 0
    else:
        lvs_match = _as_bool(_lookup(raw, METRIC_ALIASES["lvs_match"]))
    return {
        "area_um2": _as_float(_lookup(raw, METRIC_ALIASES["area_um2"])),
        "wns_ns": _as_float(_lookup(raw, METRIC_ALIASES["wns_ns"])),
        "drc_violations": drc,
        "lvs_match": lvs_match,
        "instance_count": _as_int(_lookup(raw, METRIC_ALIASES["instance_count"])),
    }


def parse_run_metrics(run_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    metrics_file = find_metrics_file(run_dir)
    if metrics_file is None:
        return {}, normalize_metrics({})
    raw = parse_metrics_file(metrics_file)
    return raw, normalize_metrics(raw)


def find_primary_gds(run_dir: Path) -> Path | None:
    preferred = [
        path
        for path in sorted(run_dir.rglob("*.gds"))
        if "final" in path.relative_to(run_dir).parts
    ]
    if preferred:
        return preferred[0]
    fallback = sorted(run_dir.rglob("*.gds"))
    return fallback[0] if fallback else None


def _artifact_kind(path: Path) -> str:
    suffix = path.suffix.lower()
    name = path.name.lower()
    if suffix in (".gds", ".gdsii"):
        return "gds"
    if suffix == ".def":
        return "def"
    if suffix in (".v", ".sv"):
        return "rtl"
    if suffix in (".lef", ".lib", ".sdc"):
        return "constraint"
    if suffix in (".json", ".csv"):
        return "metrics" if "metric" in name else "report"
    if suffix == ".log" or name.endswith((".stdout.log", ".stderr.log")):
        return "log"
    if suffix in (".rpt", ".txt", ".xml"):
        return "report"
    return "artifact"


def hash_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_artifacts(root: Path) -> list[dict[str, Any]]:
    resolved_root = root.resolve()
    artifacts: list[dict[str, Any]] = []
    for path in sorted(resolved_root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(resolved_root).as_posix()
        artifacts.append(
            {
                "kind": _artifact_kind(path),
                "uri": relative,
                "sha256": hash_file(path),
                "size": path.stat().st_size,
                "producer": "librelane",
                "inputs": [],
            }
        )
    return artifacts
