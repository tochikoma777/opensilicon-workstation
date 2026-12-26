"""Offline evidence package build/verify; works with network disabled."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any, Sequence
import zipfile

from orchestrator.contracts import ContractError, validate_evidence, validate_self_contained_html, verify_bundle_files

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL_RESOURCE = re.compile(
    r"(?:src|href)\s*=\s*[\"']\s*(?:https?:)?//", re.IGNORECASE
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_evidence_bundle(bundle_dir: Path | str) -> dict[str, Any]:
    """Verify evidence.json, SHA256SUMS, self-contained HTML and references."""
    bundle = Path(bundle_dir)
    files = sorted(
        path.relative_to(bundle).as_posix()
        for path in bundle.rglob("*")
        if path.is_file()
    )
    checks: list[dict[str, Any]] = []
    issues: list[str] = []
    evidence_path = bundle / "evidence.json"
    if not evidence_path.is_file():
        return {
            "status": "fail",
            "bundle_dir": bundle.as_posix(),
            "files": files,
            "checks": [],
            "issues": ["evidence.json missing"],
            "offline_ready": False,
        }
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    manifest_path = bundle / "manifest.json"
    is_evidence_bundle = manifest_path.is_file()
    if is_evidence_bundle:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            validate_evidence(evidence, manifest=manifest)
            verify_bundle_files(bundle, evidence)
        except (ContractError, OSError, json.JSONDecodeError) as exc:
            issues.append(f"evidence bundle invalid: {exc}")
    sums_path = bundle / "SHA256SUMS"
    if not sums_path.is_file():
        issues.append("SHA256SUMS missing")
        listed: dict[str, str] = {}
    else:
        listed = {}
        for line in sums_path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) == 2:
                listed[parts[1]] = parts[0]
    required_listed = {"index.html"}
    if not is_evidence_bundle:
        required_listed.add("evidence.json")
    for required_name in sorted(required_listed):
        if required_name not in listed:
            issues.append(f"SHA256SUMS missing required entry: {required_name}")
    for name in sorted(set(listed) | {"evidence.json", "SHA256SUMS"}):
        path = bundle / name
        if not path.is_file():
            issues.append(f"missing listed file: {name}")
            continue
        actual = _sha256(path)
        expected = listed.get(name)
        ok = expected is None or expected == actual
        checks.append(
            {
                "file": name,
                "sha256": actual,
                "listed_sha256": expected,
                "ok": ok,
            }
        )
        if not ok:
            issues.append(f"sha256 mismatch: {name}")
    html_path = bundle / "index.html"
    if html_path.is_file():
        html = html_path.read_text(encoding="utf-8")
        try:
            validate_self_contained_html(html)
        except ContractError as exc:
            issues.append(f"index.html not self-contained: {exc.message}")
        if EXTERNAL_RESOURCE.search(html):
            issues.append("index.html references external network resources")
        if is_evidence_bundle:
            # Semantic consistency against anchored HTML: catches tampering of
            # fields (claims/run_id/etc.) that SHA256SUMS' core files do not cover.
            claims = evidence.get("claims") if isinstance(evidence, dict) else None
            if isinstance(claims, list):
                html_claim_count = html.count('<article class="claim">')
                if html_claim_count != len(claims):
                    issues.append(
                        "evidence.json claims count is inconsistent with index.html"
                    )
                for claim in claims:
                    statement = claim.get("statement") if isinstance(claim, dict) else None
                    if isinstance(statement, str) and statement:
                        from html import escape

                        if escape(statement) not in html:
                            issues.append(
                                "evidence.json claim statement is missing from index.html"
                            )
                            break
            run_id = evidence.get("run_id") if isinstance(evidence, dict) else None
            if isinstance(run_id, str) and run_id:
                from html import escape

                if f"<code>{escape(run_id)}</code>" not in html:
                    issues.append("evidence.json run_id is inconsistent with index.html")
    else:
        issues.append("index.html missing")
    index_refs = (evidence.get("artifacts") or []) if isinstance(evidence, dict) else []
    missing_refs = []
    for artifact in index_refs:
        uri = artifact.get("uri") if isinstance(artifact, dict) else None
        if isinstance(uri, str) and uri and not uri.startswith(("http://", "https://")):
            candidate = bundle / uri
            if not candidate.exists():
                # Artifacts may be external CAS references in a summary bundle;
                # record them instead of pretending they are packaged.
                missing_refs.append(uri)
    return {
        "status": "pass" if not issues else "fail",
        "bundle_dir": bundle.as_posix(),
        "run_id": evidence.get("run_id") if isinstance(evidence, dict) else None,
        "files": files,
        "checks": checks,
        "issues": issues,
        "external_artifact_refs_not_packaged": missing_refs,
        "artifacts_packaged": not missing_refs,
        "packaging_scope": "summary_only_external_refs" if missing_refs else "self_contained",
        "html_self_contained": html_path.is_file() and not any("index.html" in item for item in issues),
        "offline_ready": not issues,
    }


def build_offline_package(
    bundle_dir: Path | str, output_zip: Path | str, *, overwrite: bool = False
) -> dict[str, Any]:
    bundle = Path(bundle_dir)
    destination = Path(output_zip)
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite immutable offline package: {destination}")
    verification = verify_evidence_bundle(bundle)
    if verification["status"] != "pass":
        raise ContractError(
            "OFFLINE_PACKAGE_INVALID_BUNDLE",
            "Evidence bundle failed offline verification",
            {"field": "bundle_dir", "issues": verification["issues"]},
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(bundle.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(bundle).as_posix())
    return {
        "status": "pass",
        "package": destination.as_posix(),
        "package_sha256": _sha256(destination),
        "size_bytes": destination.stat().st_size,
        "files": verification["files"],
        "offline_ready": True,
    }


def verify_offline_package(package_path: Path | str) -> dict[str, Any]:
    package = Path(package_path)
    if not package.is_file():
        return {"status": "fail", "issues": [f"package missing: {package}"]}
    with tempfile.TemporaryDirectory(prefix="osw-offline-verify-") as temp:
        extracted = Path(temp) / "bundle"
        extracted.mkdir()
        try:
            with zipfile.ZipFile(package) as archive:
                for member in archive.infolist():
                    target = (extracted / member.filename).resolve()
                    if not target.is_relative_to(extracted.resolve()):
                        return {
                            "status": "fail",
                            "issues": [f"unsafe zip member: {member.filename}"],
                            "offline_ready": False,
                        }
                archive.extractall(extracted)
        except zipfile.BadZipFile as exc:
            return {"status": "fail", "issues": [f"invalid zip: {exc}"], "offline_ready": False}
        result = verify_evidence_bundle(extracted)
        result["package"] = package.as_posix()
        result["package_sha256"] = _sha256(package)
        return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.offline_bundle")
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("bundle_dir")
    build = sub.add_parser("pack")
    build.add_argument("bundle_dir")
    build.add_argument("--output", required=True)
    build.add_argument("--overwrite", action="store_true")
    verify_zip = sub.add_parser("verify-package")
    verify_zip.add_argument("package")
    args = parser.parse_args(argv)
    if args.command == "verify":
        report = verify_evidence_bundle(args.bundle_dir)
    elif args.command == "pack":
        report = build_offline_package(args.bundle_dir, args.output, overwrite=args.overwrite)
    else:
        report = verify_offline_package(args.package)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
