"""Headless KLayout tile rasterizer, executed inside the locked LibreLane image.

Modes via OSW_TILE_MODE:
- info: write JSON metadata (bbox_um, dbu, layers) to OSW_TILE_OUTPUT
- tile: render one tile PNG to OSW_TILE_OUTPUT
"""

from __future__ import annotations

import json
import os

import klayout.db as db
import klayout.lay as lay


def _info(layout_path: str) -> dict:
    layout = db.Layout()
    layout.read(layout_path)
    top = layout.top_cell()
    bbox = top.bbox()
    dbu = float(layout.dbu)
    layers = []
    for layer_index in layout.layer_indices():
        info = layout.get_info(layer_index)
        layers.append({"layer": info.layer, "datatype": info.datatype})
    return {
        "top_cell": top.name,
        "dbu": dbu,
        "bbox_um": [bbox.left * dbu, bbox.bottom * dbu, bbox.right * dbu, bbox.top * dbu],
        "layers": sorted(layers, key=lambda item: (item["layer"], item["datatype"])),
        "layer_count": len(layers),
    }


def _render(
    layout_path: str,
    output_path: str,
    layer: str,
    box: tuple[float, float, float, float],
    width: int,
    height: int,
) -> None:
    view = lay.LayoutView()
    view.set_config("background-color", "#0b1120")
    view.load_layout(layout_path, True)
    view.max_hier()
    view.resize(width, height)
    if layer and layer not in ("all", "*"):
        for item in view.each_layer():
            source = str(getattr(item, "source", ""))
            layer_part = source.split("@", 1)[0]
            item.visible = layer_part == layer
    view.zoom_box(db.DBox(box[0], box[1], box[2], box[3]))
    view.save_image(output_path, width, height)


def main() -> int:
    layout_path = os.environ["OSW_TILE_GDS"]
    output_path = os.environ["OSW_TILE_OUTPUT"]
    mode = os.environ.get("OSW_TILE_MODE", "tile")
    if mode == "info":
        payload = _info(layout_path)
        with open(output_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, sort_keys=True)
        return 0
    layer = os.environ.get("OSW_TILE_LAYER", "all")
    width = int(os.environ.get("OSW_TILE_WIDTH", "256"))
    height = int(os.environ.get("OSW_TILE_HEIGHT", "256"))
    raw_box = [float(part) for part in os.environ["OSW_TILE_BOX"].split(",")]
    if len(raw_box) != 4:
        raise SystemExit("OSW_TILE_BOX must be x0,y0,x1,y1")
    _render(layout_path, output_path, layer, tuple(raw_box), width, height)  # type: ignore[arg-type]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
