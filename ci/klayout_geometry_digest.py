"""KLayout-based timestamp/order-independent canonical mask geometry digest.

Run inside the locked LibreLane container (klayout.db is provided there):
  python3 klayout_geometry_digest.py /work/input.gds
"""

from __future__ import annotations

from hashlib import sha256
import sys

import klayout.db as db


def _normalize_ring(points):
    pts = [(point.x, point.y) for point in points]
    if len(pts) <= 1:
        return tuple(pts)
    rotations = [tuple(pts[index:] + pts[:index]) for index in range(len(pts))]
    return min(rotations)


def _polygon_signature(polygon):
    hull = _normalize_ring(polygon.each_point_hull())
    # In this M0 GDS there are no polygons with holes; retain a hole-count marker
    # so a future hole-bearing layout cannot silently hash as a simple polygon.
    return hull, int(polygon.holes())


def geometry_digest(gds_path: str) -> str:
    layout = db.Layout()
    layout.read(gds_path)
    top = layout.top_cell()
    layers = []
    for layer_index in layout.layer_indices():
        info = layout.get_info(layer_index)
        layers.append((info.layer, info.datatype, layer_index))
    digest = sha256()
    digest.update(b"OSW-GEOMETRY-V1\n")
    for layer, datatype, layer_index in sorted(layers):
        region = db.Region(top.begin_shapes_rec(layer_index))
        region.merge()
        signatures = sorted(_polygon_signature(poly) for poly in region.each())
        digest.update(f"L {layer}/{datatype} {len(signatures)}\n".encode("ascii"))
        for hull, hole_count in signatures:
            digest.update(("H " + " ".join(f"{x},{y}" for x, y in hull) + f" holes={hole_count}\n").encode("ascii"))
    return digest.hexdigest()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: klayout_geometry_digest.py <input.gds>")
    print(geometry_digest(sys.argv[1]))
