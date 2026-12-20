"""Fetch and verify the locked Sky130 PDK archives from GitHub releases."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
from typing import Any, Sequence

import httpx
import zstandard as zstd

SKY130_VERSION = "8afc8346a57fe1ab7934ba5a6056ea8b43078e71"
SKY130_LIBRARIES = (
    "common",
    "sky130_fd_io",
    "sky130_fd_pr",
    "sky130_fd_sc_hd",
    "sky130_fd_sc_hvl",
    "sky130_ml_xx_hd",
    "sky130_sram_macros",
)
RELEASE_API = (
    "https://api.github.com/repos/chipfoundry/volare/releases/tags/"
    f"sky130-{SKY130_VERSION}"
)


def _asset_digest(asset: dict[str, Any]) -> str:
    digest = asset.get("digest")
    if not isinstance(digest, str) or not digest.startswith("sha256:"):
        raise RuntimeError(f"Release asset has no sha256 digest: {asset.get('name')}")
    return digest.split(":", 1)[1]


def _download(url: str, destination: Path, expected: str) -> None:
    digest = sha256()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream(
        "GET",
        url,
        headers={
            "Accept": "application/octet-stream",
            "User-Agent": "opensilicon-workstation-pdk-fetch",
        },
        follow_redirects=True,
        timeout=httpx.Timeout(120.0, connect=30.0),
    ) as response:
        response.raise_for_status()
        with destination.open("wb") as handle:
            for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                digest.update(chunk)
                handle.write(chunk)
    actual = digest.hexdigest()
    if actual != expected:
        destination.unlink(missing_ok=True)
        raise RuntimeError(
            f"Digest mismatch for {destination.name}: expected {expected}, got {actual}"
        )


def _extract(archive: Path, version_dir: Path) -> None:
    with zstd.open(archive, mode="rb") as stream:
        with tarfile.TarFile(fileobj=stream, mode="r") as tar:
            for member in tar:
                if member.isdir():
                    continue
                target = (version_dir / member.name).resolve()
                if not target.is_relative_to(version_dir.resolve()):
                    raise RuntimeError(f"Archive path escapes PDK directory: {member.name}")
                target.parent.mkdir(parents=True, exist_ok=True)
                extracted = tar.extractfile(member)
                if extracted is None:
                    continue
                with target.open("wb") as output:
                    output.write(extracted.read())


def fetch_sky130(
    pdk_root: Path, *, version: str = SKY130_VERSION
) -> dict[str, Any]:
    release = httpx.get(
        RELEASE_API,
        headers={"User-Agent": "opensilicon-workstation-pdk-fetch"},
        follow_redirects=True,
        timeout=30.0,
    )
    release.raise_for_status()
    assets = {asset["name"]: asset for asset in release.json()["assets"]}
    required = [f"{name}.tar.zst" for name in SKY130_LIBRARIES]
    missing = [name for name in required if name not in assets]
    if missing:
        raise RuntimeError(f"Release is missing expected assets: {missing}")

    version_dir = pdk_root / "volare/sky130/versions" / version
    version_dir.mkdir(parents=True, exist_ok=True)
    marker_path = version_dir / ".osw_verified_assets.json"
    verified: dict[str, str] = {}
    if marker_path.is_file():
        try:
            verified = json.loads(marker_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            verified = {}

    for name in required:
        asset = assets[name]
        expected = _asset_digest(asset)
        if verified.get(name) == expected:
            print(f"[pdk] verified cache: {name}")
            continue
        print(f"[pdk] downloading {name} ({asset['size']} bytes)")
        with tempfile.TemporaryDirectory(prefix="osw-pdk-") as temp:
            archive = Path(temp) / name
            _download(asset["url"], archive, expected)
            _extract(archive, version_dir)
        verified[name] = expected
        marker_path.write_text(
            json.dumps(verified, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    for variant in ("sky130A", "sky130B"):
        variant_dir = version_dir / variant
        if variant_dir.is_dir():
            (variant_dir / "SOURCES").write_text(
                f"open_pdks {version}\n", encoding="utf-8"
            )
    current_file = pdk_root / "volare/sky130/current"
    current_file.parent.mkdir(parents=True, exist_ok=True)
    current_file.write_text(version + "\n", encoding="utf-8")
    for variant in ("sky130A", "sky130B"):
        source = version_dir / variant
        link = pdk_root / variant
        if source.is_dir() and not link.exists():
            os.symlink(os.path.relpath(source, pdk_root), link)
    return {
        "pdk": "sky130A",
        "version": version,
        "root": str(pdk_root.resolve()),
        "verified_assets": verified,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.fetch_pdk")
    parser.add_argument("--pdk-root", default="pdk")
    parser.add_argument("--version", default=SKY130_VERSION)
    args = parser.parse_args(argv)
    result = fetch_sky130(Path(args.pdk_root), version=args.version)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
