"""M3 KLayout server-side tile rendering: real contract with fake renderer + API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from orchestrator import EventStore, Orchestrator
from web.backend.app import create_app
from web.backend.layout_tiles import (
    TileCache,
    TileUnavailable,
    render_layout_tile,
    tile_for_run,
)

from tests.test_m2_core import Harness, new_store

FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"fake-tile-content"


class FakeRenderer:
    def __init__(self, *, fail: bool = False):
        self.fail = fail
        self.probe_calls = 0
        self.render_calls = 0

    def probe(self, gds_path: Path):
        self.probe_calls += 1
        if self.fail:
            raise TileUnavailable("未获得 + 原因：fake renderer unavailable")
        return {
            "top_cell": "uart_top",
            "bbox_um": [0.0, 0.0, 100.0, 80.0],
            "layers": [{"layer": 68, "datatype": 20}],
        }

    def render(self, gds_path: Path, *, layer: str, box_um, width: int, height: int):
        self.render_calls += 1
        if self.fail:
            raise TileUnavailable("未获得 + 原因：fake renderer unavailable")
        assert width == 256 and height == 256
        return FAKE_PNG, {
            "renderer": "klayout-server",
            "tool": "KLayout",
            "container_image": "ghcr.io/librelane/librelane:3.0.17",
            "image_digest": "sha256:" + "1" * 64,
            "headless": True,
            "qt_platform": "offscreen",
        }


def test_render_layout_tile_lazy_pyramid_cache_and_no_pixel_persistence(tmp_path):
    gds = tmp_path / "layout.gds"
    gds.write_bytes(b"fake-gds")
    renderer = FakeRenderer()
    cache = TileCache(limit=2)
    first = render_layout_tile(
        gds,
        geometry_digest="geo-1",
        layer="all",
        z=1,
        x=1,
        y=0,
        renderer=renderer,
        cache=cache,
    )
    assert first["png"] == FAKE_PNG
    assert first["cached"] is False
    assert first["pixel_persisted"] is False
    assert first["cache_key"] == "geo-1"
    assert first["renderer"]["renderer"] == "klayout-server"
    assert first["box_um"] == [50.0, 0.0, 100.0, 40.0]
    via_definition = render_layout_tile(
        gds,
        geometry_digest="geo-1",
        layer="all",
        z=1,
        x=1,
        y=0,
        renderer=renderer,
        cache=cache,
    )
    assert via_definition["cached"] is True
    assert renderer.probe_calls == 1
    assert renderer.render_calls == 1
    # Another geometry_digest is a separate cache key (no stale tile reuse).
    second = render_layout_tile(
        gds,
        geometry_digest="geo-2",
        layer="all",
        z=0,
        x=0,
        y=0,
        renderer=renderer,
        cache=cache,
    )
    assert second["cached"] is False
    assert renderer.render_calls == 2
    assert len(cache) == 2


def test_render_layout_tile_rejects_invalid_zoom_and_coords(tmp_path):
    from orchestrator.contracts import ContractError

    gds = tmp_path / "layout.gds"
    gds.write_bytes(b"fake-gds")
    renderer = FakeRenderer()

    for kwargs in (
        {"z": -1, "x": 0, "y": 0},
        {"z": 9, "x": 0, "y": 0},
        {"z": 1, "x": 2, "y": 0},
        {"z": 0, "x": 1, "y": 0},
    ):
        try:
            render_layout_tile(
                gds,
                geometry_digest="geo-1",
                renderer=renderer,
                **kwargs,
            )
        except ContractError as exc:
            assert exc.code in ("INVALID_TILE_ZOOM", "INVALID_TILE_COORD")
        else:
            raise AssertionError(f"expected validation error for {kwargs}")


def test_tile_endpoint_png_unavailable_and_stale_cache_key(tmp_path):
    db_path = tmp_path / "events.sqlite3"
    real_gds = tmp_path / "uart_top.gds"
    real_gds.write_bytes(b"fake-gds-for-api")
    with EventStore(db_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-tile")
        h.create_and_start()
        for node_id in orch.dag.topological_order:
            if node_id == "S6":
                break
            spec = orch.dag.node(node_id)
            if node_id in h.skipped:
                continue
            if spec.kind == "gate":
                h.approve(node_id)
            else:
                h.execute_stage(node_id)
        h.execute_stage(
            "S6",
            "SUCCEEDED",
            {
                "artifacts": [
                    {
                        "kind": "gds",
                        "uri": str(real_gds),
                        "sha256": "a" * 64,
                        "geometry_digest": "geo-real",
                    }
                ],
                "layout_meta": {"bounds_um": [0.0, 0.0, 10.0, 10.0]},
            },
        )
    renderer = FakeRenderer()
    client = TestClient(create_app(db_path, tile_renderer=renderer))
    response = client.get(
        "/api/v1/runs/run-tile/layout/tiles/all/0/0/0.png?geometry_digest=geo-real"
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == FAKE_PNG
    assert response.headers["X-OSW-Tile-Renderer"] == "klayout-server"
    assert response.headers["X-OSW-Tile-Cache-Key"] == "geo-real"
    cached = client.get("/api/v1/runs/run-tile/layout/tiles/all/0/0/0.png")
    assert cached.status_code == 200

    stale = client.get(
        "/api/v1/runs/run-tile/layout/tiles/all/0/0/0.png?geometry_digest=other"
    )
    assert stale.status_code == 400
    assert stale.json()["code"] == "STALE_TILE_CACHE_KEY"

    # A renderer that cannot run returns honest 503 unavailable, never fake pixels.
    unavailable_client = TestClient(
        create_app(db_path, tile_renderer=FakeRenderer(fail=True))
    )
    unavailable = unavailable_client.get(
        "/api/v1/runs/run-tile/layout/tiles/all/1/0/0.png"
    )
    assert unavailable.status_code == 503
    assert unavailable.json()["unavailable"] is True
    assert "未获得 + 原因" in unavailable.json()["message"]


def test_tile_for_run_without_layout_is_honest(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-no-layout")
        h.create_and_start()
        try:
            tile_for_run(store, "run-no-layout", renderer=FakeRenderer())
        except TileUnavailable as exc:
            assert exc.code == "NO_LAYOUT"
            assert "未获得 + 原因" in exc.reason
        else:
            raise AssertionError("expected TileUnavailable")
