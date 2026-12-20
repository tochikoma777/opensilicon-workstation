"""EvidenceBundle validation, aggregation, and offline bundle verification."""

from __future__ import annotations

from hashlib import sha256
from html.parser import HTMLParser
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from .common import (
    ContractError,
    canonical_json_bytes,
    ensure_safe_uri,
    ensure_sha256,
    ensure_utc_timestamp,
    sha256_bytes,
    validate_schema,
)

CRITERION_RESULTS = (
    "pass",
    "fail",
    "within_noise",
    "waived",
    "unevaluated",
    "error",
)
SECTIONS = ("sim", "formal", "sta", "drc", "lvs", "density", "gds", "xor")


def aggregate_criteria(results: Sequence[str]) -> str:
    """Aggregate criteria without ever turning a non-pass result into pass."""
    if not results:
        return "error"
    unknown = [result for result in results if result not in CRITERION_RESULTS]
    if unknown:
        raise ContractError(
            "INVALID_CRITERION_RESULT",
            "Unknown Criterion result",
            {"results": unknown, "fix": f"Use one of {CRITERION_RESULTS}"},
        )
    for result in (
        "fail",
        "error",
        "unevaluated",
        "within_noise",
        "waived",
    ):
        if result in results:
            return result
    return "pass"


def validate_evidence(
    evidence: Mapping[str, Any], *, manifest: Mapping[str, Any] | None = None
) -> None:
    validate_schema(evidence, "evidence_bundle")
    ensure_utc_timestamp(evidence["generated_at"], "generated_at")
    ensure_sha256(evidence["manifest_digest"], "manifest_digest")

    for section_name in SECTIONS:
        section = evidence[section_name]
        if section.get("status") in ("not_enabled", "SKIPPED") and not section.get(
            "reason", ""
        ).strip():
            raise ContractError(
                "MISSING_SKIP_REASON",
                f"{section_name} is not executed but has no reason",
                {"field": section_name, "fix": "Provide a non-empty reason"},
            )

    noise = evidence.get("noise")
    if noise:
        for index, profile in enumerate(noise["profiles"]):
            if profile["T_low"] > profile["T_high"]:
                raise ContractError(
                    "INVALID_NOISE_INTERVAL",
                    "Noise profile has T_low greater than T_high",
                    {
                        "field": f"noise.profiles[{index}]",
                        "fix": "Provide an ordered interval",
                    },
                )
        if evidence["reproducibility_level"] == "R3":
            if noise["n_runs"] < 11 or not noise["profiles"]:
                raise ContractError(
                    "NOISE_NOT_CALIBRATED",
                    "R3 requires at least 11 paired runs and calibrated profiles",
                    {
                        "field": "noise",
                        "fix": "Calibrate T or downgrade the reproducibility level",
                    },
                )

    if manifest is not None:
        _validate_against_manifest(evidence, manifest)


def _validate_against_manifest(
    evidence: Mapping[str, Any], manifest: Mapping[str, Any]
) -> None:
    if evidence["run_id"] != manifest["run_id"]:
        raise ContractError(
            "MANIFEST_MISMATCH",
            "Evidence run_id does not match manifest",
            {"field": "run_id", "fix": "Generate evidence for the same Run"},
        )
    if evidence["manifest_digest"] != manifest["manifest_digest"]:
        raise ContractError(
            "MANIFEST_MISMATCH",
            "Evidence manifest_digest does not match frozen manifest",
            {"field": "manifest_digest", "fix": "Reference the frozen manifest"},
        )
    snapshot = manifest["input_snapshot"]
    pdk = evidence["pdk"]
    if (pdk["id"], pdk["digest"]) != (
        snapshot["pdk"]["id"],
        snapshot["pdk"]["digest"],
    ):
        raise ContractError(
            "MANIFEST_MISMATCH",
            "Evidence PDK identity or digest drifted from manifest",
            {"field": "pdk", "fix": "Match the manifest PDK snapshot"},
        )
    expected_tools = {
        tool["name"]: tool["image_digest"] for tool in snapshot["tools"]
    }
    if evidence["tool_digests"] != expected_tools:
        raise ContractError(
            "MANIFEST_MISMATCH",
            "Evidence tool digests drifted from manifest",
            {"field": "tool_digests", "fix": "Match the manifest tool snapshot"},
        )
    env = evidence["environment"]
    manifest_env = snapshot["environment"]
    for key in ("threads", "cpu_arch", "build", "seed_set"):
        if env[key] != manifest_env[key]:
            raise ContractError(
                "MANIFEST_MISMATCH",
                f"Evidence environment.{key} drifted from manifest",
                {"field": f"environment.{key}", "fix": "Use the manifest environment"},
            )
    if env["dag_revision"] != snapshot["dag_revision"]:
        raise ContractError(
            "MANIFEST_MISMATCH",
            "Evidence dag_revision drifted from manifest",
            {"field": "environment.dag_revision", "fix": "Use the manifest DAG revision"},
        )


class _DependencyParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.dependencies: list[str] = []
        self.seen_html = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "html":
            self.seen_html = True
        attr_map = {key.lower(): value or "" for key, value in attrs}
        for name in ("src", "href", "data"):
            value = attr_map.get(name, "").strip()
            if not value or value.startswith(("#", "data:")):
                continue
            if tag == "a":
                continue
            self.dependencies.append(f"<{tag} {name}={value}>")


def validate_self_contained_html(html: str) -> None:
    if not html.strip():
        raise ContractError(
            "NON_SELF_CONTAINED_HTML",
            "index.html is empty",
            {"field": "index.html", "fix": "Embed the rendered evidence document"},
        )
    parser = _DependencyParser()
    parser.feed(html)
    style_blocks = re.findall(r"<style[^>]*>(.*?)</style>", html, re.IGNORECASE | re.DOTALL)
    if parser.dependencies:
        raise ContractError(
            "NON_SELF_CONTAINED_HTML",
            "index.html contains external dependencies",
            {
                "field": "index.html",
                "dependencies": parser.dependencies,
                "fix": "Inline all scripts, styles, and fonts as data URIs",
            },
        )
    if not parser.seen_html:
        raise ContractError(
            "NON_SELF_CONTAINED_HTML",
            "index.html has no html root",
            {"field": "index.html", "fix": "Provide a complete HTML document"},
        )
    dependency_pattern = re.compile(
        r"@import\s|url\(\s*['\"]?(?!data:|#)", re.IGNORECASE
    )
    if any(dependency_pattern.search(block) for block in style_blocks):
        raise ContractError(
            "NON_SELF_CONTAINED_HTML",
            "index.html CSS references external resources",
            {"field": "index.html", "fix": "Inline imported CSS and data URIs only"},
        )


def build_checksum_manifest(files: Mapping[str, bytes | str]) -> str:
    lines = []
    for uri in sorted(files):
        ensure_safe_uri(uri, "checksum_manifest.uri")
        value = files[uri]
        data = value.encode("utf-8") if isinstance(value, str) else value
        lines.append(f"{sha256_bytes(data)}  {uri}\n")
    return "".join(lines)


def parse_checksum_manifest(content: str) -> dict[str, str]:
    entries: dict[str, str] = {}
    pattern = re.compile(r"^([0-9a-f]{64})  (.+)$")
    for line_number, line in enumerate(content.splitlines(), start=1):
        if not line.strip():
            continue
        match = pattern.fullmatch(line)
        if not match:
            raise ContractError(
                "INVALID_CHECKSUM_MANIFEST",
                "Malformed checksum manifest line",
                {
                    "field": f"checksum_manifest.line[{line_number}]",
                    "fix": "Use '<sha256>  <relative-uri>'",
                },
            )
        digest, uri = match.groups()
        ensure_safe_uri(uri, f"checksum_manifest.line[{line_number}]")
        if uri in entries:
            raise ContractError(
                "INVALID_CHECKSUM_MANIFEST",
                "Duplicate checksum manifest entry",
                {"field": uri, "fix": "List each bundle file once"},
            )
        entries[uri] = digest
    return entries


def verify_bundle_files(
    bundle_dir: Path | str, evidence: Mapping[str, Any]
) -> None:
    validate_evidence(evidence)
    root = Path(bundle_dir).resolve()
    if not root.is_dir():
        raise ContractError(
            "INVALID_BUNDLE",
            "Evidence bundle directory does not exist",
            {"field": "bundle", "fix": "Create and populate the bundle directory"},
        )
    html_path = _resolve_bundle_path(root, evidence["bundle"]["index_html"]["uri"])
    manifest_path = _resolve_bundle_path(
        root, evidence["bundle"]["checksum_manifest"]["uri"]
    )
    for path, expected, field in (
        (html_path, evidence["bundle"]["index_html"]["sha256"], "bundle.index_html"),
        (
            manifest_path,
            evidence["bundle"]["checksum_manifest"]["sha256"],
            "bundle.checksum_manifest",
        ),
    ):
        if not path.is_file():
            raise ContractError(
                "INVALID_BUNDLE",
                "Referenced bundle file is missing",
                {"field": field, "fix": f"Add {path.name} to the bundle"},
            )
        if sha256_bytes(path.read_bytes()) != expected:
            raise ContractError(
                "INVALID_BUNDLE",
                "Bundle file digest does not match evidence.json",
                {"field": field, "fix": "Regenerate evidence.json from the same model"},
            )
    validate_self_contained_html(html_path.read_text(encoding="utf-8"))
    entries = parse_checksum_manifest(manifest_path.read_text(encoding="utf-8"))
    if evidence["bundle"]["index_html"]["uri"] not in entries:
        raise ContractError(
            "INVALID_CHECKSUM_MANIFEST",
            "Checksum manifest does not cover index.html",
            {"field": "index.html", "fix": "Include index.html in the manifest"},
        )
    for uri, digest in entries.items():
        path = _resolve_bundle_path(root, uri)
        if not path.is_file() or sha256_bytes(path.read_bytes()) != digest:
            raise ContractError(
                "INVALID_CHECKSUM_MANIFEST",
                f"Bundle file is missing or changed: {uri}",
                {"field": uri, "fix": "Restore the file or regenerate checksums"},
            )
    manifest_uri = evidence["bundle"]["checksum_manifest"]["uri"]
    # evidence.json cannot include the digest of a manifest that hashes evidence.json.
    omitted = {manifest_uri, "evidence.json"}
    actual_files = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path.relative_to(root).as_posix() not in omitted
    }
    uncovered = sorted(actual_files - entries.keys())
    if uncovered:
        raise ContractError(
            "INVALID_CHECKSUM_MANIFEST",
            "Checksum manifest does not cover all bundle files",
            {"field": "checksum_manifest", "uncovered": uncovered, "fix": "Add every bundle file"},
        )


def _resolve_bundle_path(root: Path, uri: str) -> Path:
    ensure_safe_uri(uri, "bundle.uri")
    path = (root / uri).resolve()
    if not path.is_relative_to(root):
        raise ContractError(
            "UNSAFE_URI",
            "Bundle path escapes the bundle directory",
            {"field": uri, "fix": "Use a path inside the bundle"},
        )
    return path
