"""Declarative adapter.yaml loading and validation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Mapping

import yaml

from adapters.base import AdapterError

REQUIRED_FIELDS = (
    "name",
    "version_pin",
    "image_digest",
    "deterministic",
    "determinism_notes",
    "inputs",
    "outputs",
    "metrics",
    "metric_schema",
    "log_parser",
    "progress_anchors",
    "exit_criteria",
    "run",
)
IMAGE_DIGEST_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")
DIRECTIONS = ("higher_is_better", "lower_is_better", "equal")


@dataclass(frozen=True)
class AdapterConfig:
    name: str
    version_pin: str | None
    image_digest: str | None
    deterministic: bool
    determinism_notes: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    metrics: tuple[str, ...]
    metric_schema: Mapping[str, Mapping[str, Any]]
    log_parser: str
    progress_anchors: tuple[str, ...]
    exit_criteria: str
    run: tuple[str, ...]
    container: Mapping[str, Any]
    timeout_min: int
    resources: Mapping[str, Any]
    sandbox: Mapping[str, Any]


def load_adapter_config(
    path: Path | str, *, require_locked: bool = False
) -> AdapterConfig:
    config_path = Path(path)
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise AdapterError(f"Cannot read adapter config {config_path}: {exc}") from exc
    if not isinstance(raw, Mapping):
        raise AdapterError("adapter.yaml must contain a mapping")
    missing = [field for field in REQUIRED_FIELDS if field not in raw]
    if missing:
        raise AdapterError(f"adapter.yaml missing fields: {missing}")
    return validate_adapter_config(raw, require_locked=require_locked)


def validate_adapter_config(
    raw: Mapping[str, Any], *, require_locked: bool = False
) -> AdapterConfig:
    name = raw["name"]
    if not isinstance(name, str) or not name:
        raise AdapterError("adapter name must be a non-empty string")
    version_pin = raw["version_pin"]
    image_digest = raw["image_digest"]
    if require_locked:
        if not isinstance(version_pin, str) or not version_pin:
            raise AdapterError("version_pin must be locked before execution")
        if not isinstance(image_digest, str):
            raise AdapterError("image_digest must be locked before execution")
    if version_pin is not None and (not isinstance(version_pin, str) or not version_pin):
        raise AdapterError("version_pin must be a string or null")
    if image_digest is not None:
        if not isinstance(image_digest, str) or not IMAGE_DIGEST_PATTERN.fullmatch(
            image_digest
        ):
            raise AdapterError("image_digest must be null or sha256:<64 lowercase hex>")
    if not isinstance(raw["deterministic"], bool):
        raise AdapterError("deterministic must be a boolean")
    if not isinstance(raw["determinism_notes"], str) or not raw["determinism_notes"]:
        raise AdapterError("determinism_notes must be a non-empty string")
    for field in ("inputs", "outputs", "metrics"):
        value = raw[field]
        if (
            not isinstance(value, list)
            or not value
            or any(not isinstance(item, str) or not item for item in value)
        ):
            raise AdapterError(f"{field} must be a non-empty string list")
    metric_schema = raw["metric_schema"]
    if not isinstance(metric_schema, Mapping) or not metric_schema:
        raise AdapterError("metric_schema must be a mapping")
    for metric in raw["metrics"]:
        if metric not in metric_schema:
            raise AdapterError(f"metric_schema missing metric: {metric}")
    for metric, spec in metric_schema.items():
        if not isinstance(spec, Mapping):
            raise AdapterError(f"metric_schema.{metric} must be a mapping")
        for key in ("unit", "direction", "threshold", "baseline", "noise_profile"):
            if key not in spec:
                raise AdapterError(f"metric_schema.{metric} missing {key}")
        if spec["direction"] not in DIRECTIONS:
            raise AdapterError(
                f"metric_schema.{metric}.direction must be one of {DIRECTIONS}"
            )
        if not isinstance(spec["unit"], str) or not spec["unit"]:
            raise AdapterError(f"metric_schema.{metric}.unit must be a string")
        if not isinstance(spec["baseline"], bool) or not isinstance(
            spec["noise_profile"], bool
        ):
            raise AdapterError(
                f"metric_schema.{metric} baseline/noise_profile must be booleans"
            )
        threshold = spec["threshold"]
        if threshold is not None and not isinstance(threshold, (bool, int, float)):
            raise AdapterError(f"metric_schema.{metric}.threshold must be numeric, bool, or null")
    log_parser = raw["log_parser"]
    if not isinstance(log_parser, str) or not log_parser:
        raise AdapterError("log_parser must be a non-empty string")
    anchors = raw["progress_anchors"]
    if (
        not isinstance(anchors, list)
        or not anchors
        or any(not isinstance(anchor, str) or not anchor for anchor in anchors)
    ):
        raise AdapterError("progress_anchors must be a non-empty regex string list")
    for anchor in anchors:
        try:
            re.compile(anchor)
        except re.error as exc:
            raise AdapterError(f"Invalid progress anchor regex {anchor!r}: {exc}") from exc
    if not isinstance(raw["exit_criteria"], str) or not raw["exit_criteria"]:
        raise AdapterError("exit_criteria must be a non-empty expression")
    run = raw["run"]
    if not isinstance(run, list) or not run or any(not isinstance(part, str) for part in run):
        raise AdapterError("run must be a non-empty string list")

    container = raw.get(
        "container",
        {
            "runtime": "docker",
            "image": "ghcr.io/librelane/librelane",
            "workdir": "/work",
            "pdk_root": "/pdk",
        },
    )
    if not isinstance(container, Mapping):
        raise AdapterError("container must be a mapping")
    if container.get("runtime") not in ("docker", "podman"):
        raise AdapterError("container.runtime must be docker or podman")
    for key in ("image", "workdir", "pdk_root"):
        if not isinstance(container.get(key), str) or not container[key]:
            raise AdapterError(f"container.{key} must be a non-empty string")
    timeout_min = raw.get("timeout_min", 30)
    if not isinstance(timeout_min, int) or isinstance(timeout_min, bool) or timeout_min <= 0:
        raise AdapterError("timeout_min must be a positive integer")
    resources = raw.get("resources", {})
    if not isinstance(resources, Mapping):
        raise AdapterError("resources must be a mapping")
    sandbox = raw.get("sandbox", {})
    if not isinstance(sandbox, Mapping):
        raise AdapterError("sandbox must be a mapping")
    for key in ("pids_limit", "nofile_limit"):
        if key in sandbox and (
            not isinstance(sandbox[key], int) or isinstance(sandbox[key], bool) or sandbox[key] <= 0
        ):
            raise AdapterError(f"sandbox.{key} must be a positive integer")
    if "env_allowlist" in sandbox and (
        not isinstance(sandbox["env_allowlist"], list)
        or any(not isinstance(item, str) for item in sandbox["env_allowlist"])
    ):
        raise AdapterError("sandbox.env_allowlist must be a string list")
    return AdapterConfig(
        name=name,
        version_pin=version_pin,
        image_digest=image_digest,
        deterministic=raw["deterministic"],
        determinism_notes=raw["determinism_notes"],
        inputs=tuple(raw["inputs"]),
        outputs=tuple(raw["outputs"]),
        metrics=tuple(raw["metrics"]),
        metric_schema=metric_schema,
        log_parser=log_parser,
        progress_anchors=tuple(anchors),
        exit_criteria=raw["exit_criteria"],
        run=tuple(run),
        container=container,
        timeout_min=timeout_min,
        resources=resources,
        sandbox=sandbox,
    )
