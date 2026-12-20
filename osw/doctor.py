"""Environment self-check against a frozen RunManifest."""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
from typing import Any, Mapping

import yaml

from orchestrator.contracts import validate_manifest


@dataclass(frozen=True)
class EnvironmentSnapshot:
    runtime: str | None
    images: Mapping[str, str] = field(default_factory=dict)
    pdk_id: str | None = None
    pdk_digest: str | None = None
    threads: int | None = None
    cpu_arch: str | None = None
    build: str | None = None


def _safe_sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_digest(root: Path) -> str:
    """Hash relative paths and file contents of a directory deterministically."""
    digest = sha256()
    resolved = root.resolve()
    for path in sorted(resolved.rglob("*")):
        relative = path.relative_to(resolved).as_posix().encode("utf-8")
        if path.is_symlink():
            digest.update(b"L\0" + relative + b"\0" + os.readlink(path).encode())
        elif path.is_file():
            digest.update(b"F\0" + relative + b"\0")
            digest.update(bytes.fromhex(_safe_sha256_file(path)))
    return digest.hexdigest()


def _volare_current_digest(pdk_root: Path, pdk_id: str) -> str | None:
    family = "sky130" if pdk_id.lower().startswith("sky130") else pdk_id.lower()
    current = pdk_root / "volare" / family / "current"
    if not current.is_file():
        return None
    value = current.read_text(encoding="utf-8").strip()
    return value or None


class SystemProbe:
    def __init__(
        self,
        *,
        pdk_root: Path | str | None = None,
        image_refs: Mapping[str, str] | None = None,
        threads: int | None = None,
        runtime: str = "docker",
    ):
        self.pdk_root = Path(pdk_root) if pdk_root is not None else None
        self.image_refs = image_refs
        self.threads = threads
        self.runtime = runtime

    def _runtime_name(self) -> str | None:
        try:
            result = subprocess.run(
                [self.runtime, "version", "--format", "{{.Server.Version}}"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return self.runtime if result.returncode == 0 else None

    def _discover_images(self) -> dict[str, str]:
        root = Path(__file__).resolve().parents[1]
        images: dict[str, str] = {}
        for adapter_path in sorted(root.glob("adapters/*/adapter.yaml")):
            try:
                raw = yaml.safe_load(adapter_path.read_text(encoding="utf-8"))
            except (OSError, yaml.YAMLError):
                continue
            if not isinstance(raw, Mapping):
                continue
            container = raw.get("container") or {}
            image = container.get("image") if isinstance(container, Mapping) else None
            name = raw.get("name")
            version = raw.get("version_pin")
            if not isinstance(name, str) or not isinstance(image, str):
                continue
            if isinstance(version, str) and version:
                images[name] = f"{image}:{version}"
            else:
                images[name] = image
        return images

    def _inspect_image(self, ref: str) -> str | None:
        try:
            result = subprocess.run(
                [
                    self.runtime,
                    "image",
                    "inspect",
                    "--format",
                    "{{json .RepoDigests}}",
                    ref,
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode != 0:
            return None
        try:
            repo_digests = json.loads(result.stdout.strip() or "[]")
        except json.JSONDecodeError:
            return None
        for entry in repo_digests:
            if isinstance(entry, str) and "@" in entry:
                return entry.rsplit("@", 1)[1]
        return None

    def _actual_threads(self) -> int | None:
        if self.threads is not None:
            return self.threads
        configured = os.environ.get("OSW_THREADS")
        if configured:
            try:
                return int(configured)
            except ValueError:
                return None
        return os.cpu_count()

    def snapshot(self, manifest: Mapping[str, Any]) -> EnvironmentSnapshot:
        runtime = self._runtime_name()
        discovered = self._discover_images()
        configured_refs = dict(self.image_refs) if self.image_refs is not None else discovered
        images: dict[str, str] = {}
        for tool in manifest["input_snapshot"]["tools"]:
            name = tool["name"]
            ref = configured_refs.get(name)
            if ref is not None and "@" not in ref:
                actual = self._inspect_image(ref)
            else:
                fallback = f"{discovered.get(name, name)}@{tool['image_digest']}"
                actual = self._inspect_image(ref or fallback)
            if actual is not None:
                images[name] = actual
        pdk = manifest["input_snapshot"]["pdk"]
        pdk_id = None
        pdk_digest = None
        if self.pdk_root is not None:
            candidate = None
            if self.pdk_root.is_dir():
                for child in self.pdk_root.iterdir():
                    if child.is_dir() and child.name.lower() == pdk["id"].lower():
                        candidate = child
                        break
            if candidate is not None:
                pdk_id = pdk["id"]
                pdk_digest = _volare_current_digest(self.pdk_root, pdk["id"]) or tree_digest(candidate)
        return EnvironmentSnapshot(
            runtime=runtime,
            images=images,
            pdk_id=pdk_id,
            pdk_digest=pdk_digest,
            threads=self._actual_threads(),
            cpu_arch=platform.machine(),
            build="container" if runtime else "native",
        )


@dataclass(frozen=True)
class DoctorCheck:
    name: str
    expected: Any
    actual: Any
    ok: bool
    detail: str


@dataclass
class DoctorReport:
    checks: list[DoctorCheck]

    @property
    def blocked(self) -> bool:
        return any(not check.ok for check in self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "blocked": self.blocked,
            "checks": [
                {
                    "name": check.name,
                    "expected": check.expected,
                    "actual": check.actual,
                    "ok": check.ok,
                    "detail": check.detail,
                }
                for check in self.checks
            ],
        }


def compare_manifest_environment(
    manifest: Mapping[str, Any], actual: EnvironmentSnapshot
) -> DoctorReport:
    validate_manifest(manifest)
    snapshot = manifest["input_snapshot"]
    environment = snapshot["environment"]
    checks: list[DoctorCheck] = []

    expected_build = environment["build"]
    if expected_build == "container":
        runtime_ok = actual.runtime in ("docker", "podman")
        detail = "Container runtime must be available"
    else:
        runtime_ok = actual.runtime in (None, "docker", "podman")
        detail = "Native build does not require scheduling through a container"
    checks.append(
        DoctorCheck(
            "runtime",
            "container-runtime" if expected_build == "container" else "native",
            actual.runtime,
            runtime_ok,
            detail,
        )
    )
    checks.append(
        DoctorCheck(
            "build",
            expected_build,
            actual.build,
            actual.build == expected_build,
            "Manifest build mode must match the probed environment",
        )
    )

    pdk = snapshot["pdk"]
    checks.append(
        DoctorCheck(
            "pdk_id",
            pdk["id"],
            actual.pdk_id,
            actual.pdk_id == pdk["id"],
            "PDK identity must match the manifest snapshot",
        )
    )
    checks.append(
        DoctorCheck(
            "pdk_digest",
            pdk["digest"],
            actual.pdk_digest,
            actual.pdk_digest == pdk["digest"],
            "PDK content digest drift blocks execution",
        )
    )
    for tool in snapshot["tools"]:
        name = tool["name"]
        expected_digest = tool["image_digest"]
        observed = actual.images.get(name)
        checks.append(
            DoctorCheck(
                f"image:{name}",
                expected_digest,
                observed,
                observed == expected_digest,
                "Tool image digest must match the manifest snapshot",
            )
        )
    checks.append(
        DoctorCheck(
            "threads",
            environment["threads"],
            actual.threads,
            actual.threads == environment["threads"],
            "Effective execution thread count must match the manifest",
        )
    )
    checks.append(
        DoctorCheck(
            "cpu_arch",
            environment["cpu_arch"],
            actual.cpu_arch,
            actual.cpu_arch == environment["cpu_arch"],
            "CPU architecture must match the manifest",
        )
    )
    return DoctorReport(checks)
