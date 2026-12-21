"""Server-side KLayout tile rendering service.

Uses the locked LibreLane image (which ships KLayout 0.30.7 with klayout.lay)
in headless batch mode. Tiles are cached in memory only keyed by
geometry_digest; screen-pixel coordinates are never persisted.
"""

from __future__ import annotations

from collections import OrderedDict
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any, Mapping

from orchestrator.contracts import ContractError
from orchestrator.event_store import EventStore

from web.backend.layout import (
    LOCKED_KLAYOUT_IMAGE,
    LOCKED_KLAYOUT_IMAGE_DIGEST,
    layout_projection,
)
from web.backend.projection import RunNotFoundError

ROOT = Path(__file__).resolve().parents[2]
TILE_SCRIPT = ROOT / "ci" / "klayout_tile_render.py"
DEFAULT_TILE_SIZE = 256
MAX_ZOOM = 8
L1_TILE_CACHE_LIMIT = 128


class TileUnavailable(RuntimeError):
    def __init__(self, reason: str, *, code: str = "TILE_RENDER_UNAVAILABLE"):
        super().__init__(reason)
        self.code = code
        self.reason = reason


class KLayoutDockerTileRenderer:
    """Runs ci/klayout_tile_render.py inside the locked LibreLane image."""

    def __init__(
        self,
        *,
        image: str = LOCKED_KLAYOUT_IMAGE,
        image_digest: str = LOCKED_KLAYOUT_IMAGE_DIGEST,
        timeout_seconds: int = 120,
    ):
        self.image = image
        self.image_digest = image_digest
        self.timeout_seconds = timeout_seconds

    def _available(self) -> tuple[bool, str]:
        if shutil.which("docker") is None:
            return False, "未获得 + 原因：docker CLI 不可用，无法启动 KLayout 服务端渲染容器"
        if not TILE_SCRIPT.is_file():
            return False, f"未获得 + 原因：缺少瓦片渲染脚本 {TILE_SCRIPT}"
        return True, ""

    def _run(
        self,
        gds_path: Path,
        *,
        mode: str,
        extra_env: Mapping[str, str] | None = None,
    ) -> tuple[dict[str, Any] | bytes, dict[str, Any]]:
        available, reason = self._available()
        if not available:
            raise TileUnavailable(reason)
        if not gds_path.is_file():
            raise TileUnavailable(
                f"未获得 + 原因：GDS 文件不存在（{gds_path}），无法渲染真实瓦片",
                code="GDS_NOT_FOUND",
            )
        with tempfile.TemporaryDirectory(prefix="osw-klayout-tile-") as temp:
            output_dir = Path(temp) / "out"
            output_dir.mkdir()
            output_name = "info.json" if mode == "info" else "tile.png"
            command = [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--tmpfs",
                "/tmp:rw,size=64m",
                "--entrypoint",
                "klayout",
                "-e",
                "QT_QPA_PLATFORM=offscreen",
                "-e",
                f"OSW_TILE_MODE={mode}",
                "-e",
                f"OSW_TILE_GDS=/input/{gds_path.name}",
                "-e",
                f"OSW_TILE_OUTPUT=/output/{output_name}",
                "-v",
                f"{gds_path.parent.resolve()}:/input:ro",
                "-v",
                f"{output_dir.resolve()}:/output:rw",
                "-v",
                f"{TILE_SCRIPT.resolve()}:/render.py:ro",
            ]
            for key, value in (extra_env or {}).items():
                command.extend(["-e", f"{key}={value}"])
            command.extend(
                [
                    self.image if self.image.startswith("ghcr.io/") and "@" in self.image else f"{self.image}@{self.image_digest}",
                    "-b",
                    "-r",
                    "/render.py",
                ]
            )
            try:
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_seconds,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise TileUnavailable(
                    f"未获得 + 原因：KLayout 容器渲染失败：{exc}",
                    code="TILE_RENDER_FAILED",
                ) from exc
            if completed.returncode != 0:
                detail = (completed.stderr or completed.stdout or "").strip()[-1000:]
                raise TileUnavailable(
                    f"未获得 + 原因：KLayout 瓦片渲染返回 {completed.returncode}：{detail}",
                    code="TILE_RENDER_FAILED",
                )
            output_path = output_dir / output_name
            if not output_path.is_file() or output_path.stat().st_size == 0:
                raise TileUnavailable(
                    "未获得 + 原因：KLayout 未产出非空输出文件",
                    code="TILE_RENDER_FAILED",
                )
            data = output_path.read_bytes()
            meta = {
                "renderer": "klayout-server",
                "tool": "KLayout",
                "container_image": self.image,
                "image_digest": self.image_digest,
                "headless": True,
                "qt_platform": "offscreen",
            }
            if mode == "info":
                try:
                    return json.loads(data.decode("utf-8")), meta
                except json.JSONDecodeError as exc:
                    raise TileUnavailable(
                        f"未获得 + 原因：KLayout 信息输出不是 JSON：{exc}",
                        code="TILE_RENDER_FAILED",
                    ) from exc
            return data, meta

    def probe(self, gds_path: Path) -> dict[str, Any]:
        info, meta = self._run(gds_path, mode="info")
        assert isinstance(info, dict)
        info["renderer_meta"] = meta
        return info

    def render(
        self,
        gds_path: Path,
        *,
        layer: str,
        box_um: tuple[float, float, float, float],
        width: int,
        height: int,
    ) -> tuple[bytes, dict[str, Any]]:
        data, meta = self._run(
            gds_path,
            mode="tile",
            extra_env={
                "OSW_TILE_LAYER": layer,
                "OSW_TILE_WIDTH": str(width),
                "OSW_TILE_HEIGHT": str(height),
                "OSW_TILE_BOX": ",".join(f"{value:.9f}" for value in box_um),
            },
        )
        assert isinstance(data, bytes)
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise TileUnavailable(
                "未获得 + 原因：KLayout 输出不是 PNG 文件",
                code="TILE_RENDER_FAILED",
            )
        return data, meta


class TileCache:
    """Bounded in-memory LRU keyed by geometry_digest, never persisted as pixels."""

    def __init__(self, limit: int = L1_TILE_CACHE_LIMIT):
        self.limit = limit
        self._items: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()

    def get(self, key: tuple[Any, ...]) -> dict[str, Any] | None:
        value = self._items.get(key)
        if value is not None:
            self._items.move_to_end(key)
        return value

    def put(self, key: tuple[Any, ...], value: dict[str, Any]) -> None:
        self._items[key] = value
        self._items.move_to_end(key)
        while len(self._items) > self.limit:
            self._items.popitem(last=False)

    def clear(self) -> None:
        self._items.clear()

    def __len__(self) -> int:
        return len(self._items)


TILE_CACHE = TileCache()


def _resolve_gds_path(uri: str | None) -> Path | None:
    if not isinstance(uri, str) or not uri:
        return None
    if uri.startswith(("http://", "https://")):
        return None
    candidate = Path(uri)
    if candidate.is_absolute():
        return candidate if candidate.is_file() else None
    for base in (ROOT, Path.cwd(), ROOT / "runs"):
        path = base / uri
        if path.is_file():
            return path
    return None


def _subdivide_box(
    bounds: tuple[float, float, float, float], z: int, x: int, y: int
) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = bounds
    if z == 0:
        if x != 0 or y != 0:
            raise ContractError(
                "INVALID_TILE_COORD",
                "At zoom 0 only tile 0/0 exists",
                {"field": "x,y", "fix": "Use x=0,y=0"},
            )
        return bounds
    grid = 2**z
    if x < 0 or y < 0 or x >= grid or y >= grid:
        raise ContractError(
            "INVALID_TILE_COORD",
            f"Tile x/y out of range for zoom {z}: {x}/{y}",
            {"field": "x,y", "fix": f"Use 0 <= x,y < {grid}"},
        )
    width = (x1 - x0) / grid
    height = (y1 - y0) / grid
    return (
        x0 + x * width,
        y0 + y * height,
        x0 + (x + 1) * width,
        y0 + (y + 1) * height,
    )


def render_layout_tile(
    gds_path: Path | str,
    *,
    geometry_digest: str,
    layer: str = "all",
    z: int = 0,
    x: int = 0,
    y: int = 0,
    width: int = DEFAULT_TILE_SIZE,
    height: int = DEFAULT_TILE_SIZE,
    renderer: Any = None,
    cache: TileCache | None = None,
) -> dict[str, Any]:
    renderer = renderer or KLayoutDockerTileRenderer()
    cache = cache if cache is not None else TILE_CACHE
    if isinstance(z, bool) or not isinstance(z, int) or z < 0 or z > MAX_ZOOM:
        raise ContractError(
            "INVALID_TILE_ZOOM",
            f"Tile zoom must be 0..{MAX_ZOOM}",
            {"field": "z", "fix": f"Use z between 0 and {MAX_ZOOM}"},
        )
    if width <= 0 or width > 1024 or height <= 0 or height > 1024:
        raise ContractError(
            "INVALID_TILE_SIZE",
            "Tile width/height must be 1..1024",
            {"field": "width,height", "fix": "Use tile size <= 1024"},
        )
    path = Path(gds_path)
    key = (geometry_digest, str(path), layer, z, x, y, width, height)
    cached = cache.get(key)
    if cached is not None:
        return {**cached, "cached": True}
    try:
        info = renderer.probe(path)
    except TileUnavailable:
        raise
    except Exception as exc:  # pragma: no cover - defensive for alternative renderers
        raise TileUnavailable(f"未获得 + 原因：KLayout 布局探测失败：{exc}") from exc
    bounds = info.get("bbox_um")
    if not isinstance(bounds, list) or len(bounds) != 4:
        raise TileUnavailable("未获得 + 原因：KLayout 未返回有效 bbox_um")
    box = _subdivide_box(
        (float(bounds[0]), float(bounds[1]), float(bounds[2]), float(bounds[3])),
        z,
        x,
        y,
    )
    try:
        png, meta = renderer.render(
            path, layer=layer, box_um=box, width=width, height=height
        )
    except TileUnavailable:
        raise
    except Exception as exc:  # pragma: no cover
        raise TileUnavailable(f"未获得 + 原因：KLayout 瓦片栅格化失败：{exc}") from exc
    result = {
        "png": png,
        "png_sha256": sha256(png).hexdigest(),
        "size_bytes": len(png),
        "geometry_digest": geometry_digest,
        "cache_key": geometry_digest,
        "layer": layer,
        "z": z,
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "box_um": list(box),
        "bbox_um": [float(value) for value in bounds],
        "layers": info.get("layers", []),
        "top_cell": info.get("top_cell"),
        "renderer": meta,
        "cached": False,
        "pixel_persisted": False,
    }
    cache.put(key, {**result})
    return result


def tile_for_run(
    store: EventStore,
    run_id: str,
    *,
    layer: str = "all",
    z: int = 0,
    x: int = 0,
    y: int = 0,
    geometry_digest: str | None = None,
    width: int = DEFAULT_TILE_SIZE,
    height: int = DEFAULT_TILE_SIZE,
    renderer: Any = None,
) -> dict[str, Any]:
    layout = layout_projection(store, run_id)
    if layout["status"] != "ready" or not layout.get("geometry_digest"):
        raise TileUnavailable(
            "未获得 + 原因：Run 尚无带 geometry_digest 的 GDS 版图产物",
            code="NO_LAYOUT",
        )
    digest = layout["geometry_digest"]
    if geometry_digest and geometry_digest != digest:
        raise ContractError(
            "STALE_TILE_CACHE_KEY",
            "Requested geometry_digest does not match current layout geometry_digest",
            {"field": "geometry_digest", "fix": "Reload layout projection first"},
        )
    gds_uri = layout.get("gds_uri")
    path = _resolve_gds_path(gds_uri)
    if path is None:
        raise TileUnavailable(
            f"未获得 + 原因：事件中的 GDS 引用无法解析为本机文件（{gds_uri}）；"
            "真实瓦片渲染需要可定位的 GDS 文件",
            code="GDS_NOT_FOUND",
        )
    return render_layout_tile(
        path,
        geometry_digest=digest,
        layer=layer,
        z=z,
        x=x,
        y=y,
        width=width,
        height=height,
        renderer=renderer,
    )
