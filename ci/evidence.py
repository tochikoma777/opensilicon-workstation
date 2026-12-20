"""Generate and verify a self-contained evidence bundle directory."""

from __future__ import annotations

from copy import deepcopy
from html import escape
import json
from pathlib import Path
import re
from typing import Any, Mapping

from orchestrator.contracts import (
    ContractError,
    build_checksum_manifest,
    canonical_json_bytes,
    validate_evidence,
    validate_manifest,
    validate_self_contained_html,
    verify_bundle_files,
)
from orchestrator.contracts.common import sha256_bytes

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def bundle_artifact_name(run_id: str, revision_digest: str) -> str:
    return f"evidence-{run_id}-{revision_digest}"


def _json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    head = "".join(f"<th>{escape(header)}</th>" for header in headers)
    body = []
    for row in rows:
        cells = "".join(f"<td>{escape(str(cell))}</td>" for cell in row)
        body.append(f"<tr>{cells}</tr>")
    return (
        "<table><thead><tr>"
        + head
        + "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table>"
    )


def render_index_html(
    evidence: Mapping[str, Any],
    *,
    metrics: Mapping[str, Any],
    reproducibility: Mapping[str, Any],
) -> str:
    r_items = "".join(
        f'<li><strong>{key.upper()}</strong> '
        f'{escape(str(reproducibility[key]["status"]))} — '
        f'{escape(str(reproducibility[key].get("reason", "")))}</li>'
        for key in ("r1", "r2", "r3", "r4")
    )
    criteria_rows = [
        [item.get("id"), item.get("expression"), item.get("result")]
        for item in evidence.get("criteria", [])
    ]
    artifact_rows = [
        [
            item.get("kind"),
            item.get("uri"),
            item.get("sha256"),
            item.get("geometry_digest") or "—",
        ]
        for item in evidence.get("artifacts", [])
    ]
    claims = "".join(
        "<article class=\"claim\"><h3>{}</h3><dl>"
        "<dt>依据</dt><dd>{}</dd><dt>验证</dt><dd>{}</dd>"
        "<dt>边界</dt><dd>{}</dd><dt>证据</dt><dd><code>{}</code></dd>"
        "</dl></article>".format(
            escape(str(item.get("statement", ""))),
            escape(str(item.get("basis", ""))),
            escape(str(item.get("verification", ""))),
            escape(str(item.get("boundary", ""))),
            escape(json.dumps(item.get("evidence_refs", []), ensure_ascii=False)),
        )
        for item in evidence.get("claims", [])
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>OSW Evidence · {escape(str(evidence.get("run_id")))}</title>
<style>
body {{ margin: 0; padding: 2rem; background: #f8fafc; color: #0f172a; font-family: system-ui, sans-serif; }}
main {{ max-width: 1100px; margin: 0 auto; }}
section {{ background: white; border: 1px solid #cbd5e1; border-radius: 8px; padding: 1rem; margin: 1rem 0; }}
code, pre {{ font-family: ui-monospace, monospace; overflow-wrap: anywhere; }}
table {{ border-collapse: collapse; width: 100%; font-size: 0.85rem; }}
th, td {{ border: 1px solid #cbd5e1; padding: 0.4rem; text-align: left; vertical-align: top; }}
.badge {{ display: inline-block; border: 1px solid #334155; border-radius: 999px; padding: 0.15rem 0.6rem; margin-right: 0.4rem; }}
.claim {{ border-top: 1px solid #e2e8f0; padding-top: 0.75rem; }}
</style>
</head>
<body>
<main>
<h1>OpenSilicon Workstation Evidence</h1>
<section>
<span class="badge">S: {escape(str(evidence.get("self_evidence_level")))}</span>
<span class="badge">R: {escape(str(evidence.get("reproducibility_level")))}</span>
<p>Run: <code>{escape(str(evidence.get("run_id")))}</code></p>
<p>manifest_digest: <code>{escape(str(evidence.get("manifest_digest")))}</code></p>
</section>
<section><h2>Reproducibility</h2><ul>{r_items}</ul></section>
<section><h2>Criteria</h2>{_table(["id", "expression", "result"], criteria_rows)}</section>
<section><h2>Claims</h2>{claims}</section>
<section><h2>Artifacts</h2>{_table(["kind", "uri", "sha256", "geometry_digest"], artifact_rows)}</section>
<section><h2>Metrics</h2><pre>{escape(json.dumps(metrics, ensure_ascii=False, indent=2, sort_keys=True))}</pre></section>
</main>
</body>
</html>
"""


def _validate_inputs(
    manifest: Mapping[str, Any],
    evidence: Mapping[str, Any],
    provenance: Mapping[str, Any],
    reproducibility: Mapping[str, Any],
) -> None:
    validate_manifest(manifest)
    validate_evidence(evidence, manifest=manifest)
    for key in ("run_id", "manifest_digest"):
        if provenance.get(key) != manifest[key]:
            raise ContractError(
                "PROVENANCE_MISMATCH",
                f"provenance.{key} does not match the manifest",
                {"field": f"provenance.{key}", "fix": "Generate provenance for this Run"},
            )
    for key in ("r1", "r2", "r3", "r4"):
        if not isinstance(reproducibility.get(key), Mapping):
            raise ContractError(
                "INVALID_REPRODUCIBILITY",
                f"reproducibility.{key} is required",
                {"field": f"reproducibility.{key}", "fix": "Use evaluate_reproducibility output"},
            )
    if reproducibility["r4"].get("status") != "observed":
        raise ContractError(
            "INVALID_REPRODUCIBILITY",
            "R4 must be reported as observed, not pass/fail",
            {"field": "reproducibility.r4.status", "fix": "Use status='observed'"},
        )


def write_evidence_bundle(
    manifest: Mapping[str, Any],
    evidence: Mapping[str, Any],
    *,
    metrics: Mapping[str, Any],
    provenance: Mapping[str, Any],
    reproducibility: Mapping[str, Any],
    output_root: Path | str = "evidence",
    revision_digest: str | None = None,
) -> dict[str, Any]:
    _validate_inputs(manifest, evidence, provenance, reproducibility)
    if not metrics:
        raise ContractError(
            "INVALID_METRICS",
            "metrics.json requires non-empty measured metrics",
            {"field": "metrics", "fix": "Provide real measured metrics"},
        )
    run_id = manifest["run_id"]
    revision = revision_digest or manifest["manifest_digest"]
    if not SAFE_NAME.fullmatch(run_id) or not SAFE_NAME.fullmatch(revision):
        raise ContractError(
            "UNSAFE_BUNDLE_NAME",
            "run_id and revision_digest must be safe path segments",
            {"fix": "Use only letters, digits, dot, underscore, and hyphen"},
        )
    bundle_dir = Path(output_root) / f"{run_id}-{revision}"
    if bundle_dir.exists():
        raise FileExistsError(f"Evidence bundle already exists and is immutable: {bundle_dir}")

    document = deepcopy(dict(evidence))
    document.setdefault("bundle", {})
    document["bundle"]["index_html"] = {"uri": "index.html", "sha256": "0" * 64}
    document["bundle"]["checksum_manifest"] = {"uri": "SHA256SUMS", "sha256": "0" * 64}
    html_text = render_index_html(
        document, metrics=metrics, reproducibility=reproducibility
    )
    validate_self_contained_html(html_text)
    html_bytes = html_text.encode("utf-8")
    document["bundle"]["index_html"]["sha256"] = sha256_bytes(html_bytes)

    core_files = {
        "manifest.json": _json_bytes(manifest),
        "metrics.json": _json_bytes(metrics),
        "provenance.json": _json_bytes(provenance),
        "reproducibility.json": _json_bytes(reproducibility),
        "index.html": html_bytes,
    }
    checksum_text = build_checksum_manifest(core_files)
    checksum_bytes = checksum_text.encode("utf-8")
    document["bundle"]["checksum_manifest"]["sha256"] = sha256_bytes(checksum_bytes)
    validate_evidence(document, manifest=manifest)

    bundle_dir.mkdir(parents=True, exist_ok=False)
    try:
        for name, data in core_files.items():
            (bundle_dir / name).write_bytes(data)
        (bundle_dir / "evidence.json").write_bytes(_json_bytes(document))
        (bundle_dir / "SHA256SUMS").write_bytes(checksum_bytes)
        verify_bundle_files(bundle_dir, document)
    except Exception:
        for path in sorted(bundle_dir.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        if bundle_dir.exists():
            bundle_dir.rmdir()
        raise
    return {
        "bundle_dir": str(bundle_dir),
        "bundle_id": f"{run_id}-{revision}",
        "artifact_name": bundle_artifact_name(run_id, revision),
        "files": sorted(
            ["evidence.json", "manifest.json", "metrics.json", "provenance.json", "reproducibility.json", "index.html", "SHA256SUMS"]
        ),
        "evidence_sha256": sha256_bytes(canonical_json_bytes(document)),
    }
