"""Layout v1 projection: µm/geometry storage, .lyp parsing, DRC overlay, tile plan."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping, Sequence
import xml.etree.ElementTree as ET

from orchestrator.contracts import ContractError
from orchestrator.engine import Orchestrator
from orchestrator.event_store import EventStore

FORBIDDEN_PIXEL_KEYS = {
    "px",
    "py",
    "x_px",
    "y_px",
    "pixel",
    "screen_x",
    "screen_y",
    "viewport_x",
    "viewport_y",
}
LOCKED_KLAYOUT_IMAGE = "ghcr.io/librelane/librelane:3.0.17"
LOCKED_KLAYOUT_IMAGE_DIGEST = (
    "sha256:167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e"
)


def parse_lyp(source: Path | str, *, origin: str = "pdk") -> list[dict[str, Any]]:
    """Parse KLayout .lyp XML as data into effective layer properties."""
    if isinstance(source, Path) or (isinstance(source, str) and not source.lstrip().startswith("<")):
        path = Path(source)
        if not path.is_file():
            return []
        text = path.read_text(encoding="utf-8")
    else:
        text = str(source)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ContractError(
            "INVALID_LYP",
            f"Invalid .lyp XML: {exc}",
            {"field": "lyp", "fix": "Provide valid KLayout layer properties XML"},
        ) from exc
    layers: list[dict[str, Any]] = []
    for index, prop in enumerate(root.findall(".//properties")):
        name = (prop.findtext("name") or "").strip()
        source_ref = (prop.findtext("source") or "").strip()
        layer_num: int | None = None
        datatype: int | None = None
        if source_ref:
            head = source_ref.split("@", 1)[0]
            parts = head.split("/", 1)
            if len(parts) == 2 and parts[0].strip().lstrip("-").isdigit() and parts[1].strip().isdigit():
                layer_num = int(parts[0])
                datatype = int(parts[1])
        if layer_num is None and name.endswith(")"):
            marker = name.rsplit("-", 1)[-1].strip()
            if marker.endswith(")") and "/" in marker:
                left, right = marker[:-1].split("/", 1)
                if left.strip().lstrip("-").isdigit() and right.strip().isdigit():
                    layer_num = int(left)
                    datatype = int(right)
        layers.append(
            {
                "key": (
                    f"{layer_num}/{datatype}"
                    if layer_num is not None and datatype is not None
                    else source_ref or name or f"layer-{index}"
                ),
                "layer": layer_num,
                "datatype": datatype,
                "name": name,
                "source": source_ref,
                "visible": (prop.findtext("visible") or "true").strip().lower() == "true",
                "valid": (prop.findtext("valid") or "true").strip().lower() == "true",
                "transparent": (prop.findtext("transparent") or "false").strip().lower()
                == "true",
                "frame_color": (prop.findtext("frame-color") or "").strip() or None,
                "fill_color": (prop.findtext("fill-color") or "").strip() or None,
                "frame_brightness": _number_text(prop.findtext("frame-brightness")),
                "fill_brightness": _number_text(prop.findtext("fill-brightness")),
                "line_style": (prop.findtext("line-style") or "").strip() or None,
                "width": _number_text(prop.findtext("width")),
                "origin": origin,
                "overridden": False,
            }
        )
    return layers


def _number_text(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        return float(value.strip())
    except ValueError:
        return None


def merge_layer_properties(
    base_layers: Sequence[Mapping[str, Any]],
    *,
    project_layers: Sequence[Mapping[str, Any]] | None = None,
    session_layers: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Apply PDK -> project -> session overrides (three-layer precedence)."""
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for origin, group in (
        ("pdk", base_layers),
        ("project", project_layers or []),
        ("session", session_layers or []),
    ):
        for raw in group:
            item = dict(raw)
            key = item.get("key") or item.get("source") or item.get("name")
            if not key:
                continue
            item.setdefault("origin", origin)
            if key in merged:
                previous = merged[key]
                merged[key] = {
                    **previous,
                    **{
                        field: value
                        for field, value in item.items()
                        if value is not None
                    },
                    "origin": origin,
                    "overridden": True,
                    "overridden_origins": sorted(
                        {*previous.get("overridden_origins", []), previous.get("origin", "pdk")}
                    ),
                }
            else:
                merged[key] = item
                order.append(key)
    return [merged[key] for key in order]


def _check_no_pixels(value: Any, field: str = "geometry") -> None:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            if str(key).lower() in FORBIDDEN_PIXEL_KEYS:
                raise ContractError(
                    "PIXEL_COORDINATE_FORBIDDEN",
                    f"Pixel coordinate key is forbidden: {key}",
                    {
                        "field": f"{field}.{key}",
                        "fix": "Store geometry coordinates in µm, never screen pixels",
                    },
                )
            _check_no_pixels(nested, f"{field}.{key}")
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            _check_no_pixels(nested, f"{field}[{index}]")


def normalize_drc_violation(
    raw: Mapping[str, Any], *, run_id: str
) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise ContractError(
            "INVALID_DRC_VIOLATION",
            "DRC violation must be an object",
            {"field": "drc.violations", "fix": "Provide structured violation fields"},
        )
    _check_no_pixels(raw, "drc.violations")
    rule_id = raw.get("rule_id")
    geometry = raw.get("geometry")
    layer = raw.get("layer")
    if not isinstance(rule_id, str) or not rule_id:
        raise ContractError(
            "INVALID_DRC_VIOLATION",
            "DRC violation requires rule_id",
            {"field": "rule_id", "fix": "Provide rule_id"},
        )
    if not isinstance(layer, str) or not layer:
        raise ContractError(
            "INVALID_DRC_VIOLATION",
            "DRC violation requires layer",
            {"field": "layer", "fix": "Provide layer name or layer/datatype"},
        )
    if not isinstance(geometry, Mapping):
        raise ContractError(
            "INVALID_DRC_VIOLATION",
            "DRC violation requires geometry in µm",
            {"field": "geometry", "fix": "Provide bbox/polygon geometry with unit='um'"},
        )
    unit = geometry.get("unit", "um")
    if unit not in ("um", "µm"):
        raise ContractError(
            "INVALID_DRC_GEOMETRY_UNIT",
            f"DRC geometry unit must be µm, got {unit!r}",
            {"field": "geometry.unit", "fix": "Store geometry in µm"},
        )
    geo = dict(geometry)
    geo["unit"] = "um"
    if geo.get("type") == "bbox":
        for key in ("x_min", "y_min", "x_max", "y_max"):
            if not isinstance(geo.get(key), (int, float)) or isinstance(geo.get(key), bool):
                raise ContractError(
                    "INVALID_DRC_VIOLATION",
                    f"BBox geometry requires numeric {key}",
                    {"field": f"geometry.{key}", "fix": "Provide µm coordinates"},
                )
        if geo["x_min"] > geo["x_max"] or geo["y_min"] > geo["y_max"]:
            raise ContractError(
                "INVALID_DRC_VIOLATION",
                "BBox geometry bounds are inverted",
                {"field": "geometry", "fix": "Order min/max coordinates"},
            )
    elif geo.get("type") == "polygon":
        points = geo.get("points")
        if not isinstance(points, list) or len(points) < 3:
            raise ContractError(
                "INVALID_DRC_VIOLATION",
                "Polygon geometry requires at least three points",
                {"field": "geometry.points", "fix": "Provide µm polygon points"},
            )
    return {
        "rule_id": rule_id,
        "severity": raw.get("severity", "error"),
        "layer": layer,
        "cell_path": raw.get("cell_path"),
        "geometry": geo,
        "message": raw.get("message", ""),
        "tool": raw.get("tool", "unknown"),
        "run_id": raw.get("run_id", run_id),
        "checksum": raw.get("checksum"),
    }


def _collect_layout_data(events: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    artifacts: list[dict[str, Any]] = []
    violations: list[Mapping[str, Any]] = []
    cells: dict[str, dict[str, Any]] = {}
    layout_meta: dict[str, Any] = {}
    for event in events:
        event_type = event["type"]
        payload = event["payload"]
        node_id = event.get("node_id")
        if event_type == "StageExecutionResult":
            result = payload.get("result")
            if not isinstance(result, Mapping):
                continue
            for artifact in result.get("artifacts", []):
                if isinstance(artifact, Mapping):
                    kind = str(artifact.get("kind", "")).lower()
                    if kind in ("gds", "gdsii", "layout", "def"):
                        entry = dict(artifact)
                        entry.setdefault("node_id", node_id)
                        entry.setdefault("attempt", payload.get("attempt"))
                        artifacts.append(entry)
            drc = result.get("drc")
            if isinstance(drc, Mapping) and isinstance(drc.get("violations"), list):
                violations.extend(
                    item for item in drc["violations"] if isinstance(item, Mapping)
                )
            if isinstance(result.get("drc_violations"), list):
                violations.extend(
                    item for item in result["drc_violations"] if isinstance(item, Mapping)
                )
            netlist = result.get("netlist")
            if isinstance(netlist, Mapping):
                for cell in netlist.get("cells", []):
                    if isinstance(cell, Mapping) and isinstance(cell.get("name"), str):
                        cells[cell["name"]] = dict(cell)
            for cell in result.get("cells", []) if isinstance(result.get("cells"), list) else []:
                if isinstance(cell, Mapping) and isinstance(cell.get("name"), str):
                    cells[cell["name"]] = dict(cell)
            if result.get("layout_meta") and isinstance(result["layout_meta"], Mapping):
                layout_meta.update(dict(result["layout_meta"]))
        elif event_type == "ArtifactPublished":
            artifact = payload.get("artifact", payload)
            if isinstance(artifact, Mapping):
                kind = str(artifact.get("kind", "")).lower()
                if kind in ("gds", "gdsii", "layout", "def"):
                    entry = dict(artifact)
                    entry.setdefault("node_id", node_id)
                    artifacts.append(entry)
    return {
        "artifacts": artifacts,
        "violations": violations,
        "cells": cells,
        "layout_meta": layout_meta,
    }


def _resolve_pdk_lyp() -> Path | None:
    candidate = Path(os.environ.get("OSW_PDK_ROOT", "pdk"))
    if not candidate.is_dir():
        return None
    for path in sorted(candidate.glob("volare/sky130/versions/*/sky130A/libs.tech/klayout/tech/sky130A.lyp")):
        return path
    for path in sorted(candidate.glob("**/*.lyp")):
        if path.name == "sky130A.lyp":
            return path
    return None


def layout_projection(
    store: EventStore,
    run_id: str,
    *,
    project_lyp: Path | str | None = None,
    session_layers: Sequence[Mapping[str, Any]] | None = None,
    tile_size_um: float = 50.0,
) -> dict[str, Any]:
    events = store.list_events(run_id, 0)
    if not events:
        from web.backend.projection import RunNotFoundError

        raise RunNotFoundError(run_id)
    state = Orchestrator(store).replay(run_id)
    collected = _collect_layout_data(events)
    violations = [
        normalize_drc_violation(item, run_id=run_id) for item in collected["violations"]
    ]
    pdk_lyp = _resolve_pdk_lyp()
    base_layers = parse_lyp(pdk_lyp, origin="pdk") if pdk_lyp else []
    project_layers: list[dict[str, Any]] = []
    if project_lyp is not None:
        project_layers = parse_lyp(project_lyp, origin="project")
    session_parsed: list[dict[str, Any]] = []
    for raw in session_layers or []:
        if not isinstance(raw, Mapping):
            continue
        item = dict(raw)
        if "key" not in item:
            layer_num = item.get("layer")
            dt = item.get("datatype")
            item["key"] = (
                f"{layer_num}/{dt}" if layer_num is not None and dt is not None else item.get("name")
            )
        item["origin"] = "session"
        session_parsed.append(item)
    layers = merge_layer_properties(
        base_layers,
        project_layers=project_layers,
        session_layers=session_parsed,
    )
    gds_candidates = [
        item
        for item in collected["artifacts"]
        if str(item.get("kind", "")).lower() in ("gds", "gdsii", "layout")
    ]
    selected = gds_candidates[-1] if gds_candidates else None
    geometry_digest = selected.get("geometry_digest") if selected else None
    if selected is not None and not geometry_digest:
        geometry_digest = collected["layout_meta"].get("geometry_digest")
    gds_uri = selected.get("uri") if selected else None
    attempts = sorted(
        {
            item.get("attempt")
            for item in gds_candidates
            if item.get("attempt") is not None
        }
    )
    renderer = {
        "authority": "klayout-server",
        "adapter": "klayout",
        "tool": "KLayout",
        "container_image": LOCKED_KLAYOUT_IMAGE,
        "image_digest": LOCKED_KLAYOUT_IMAGE_DIGEST,
        "wasm": {
            "role": "experimental_adapter_only",
            "authoritative": False,
        },
        "note": (
            "KLayout 服务端为权威渲染器；WASM（kwasm）仅作实验 adapter，"
            "不作为唯一依赖或权威等价来源"
        ),
    }
    tile_plan = {
        "lazy": True,
        "render_on_open_only": True,
        "trigger_stage": "S6+",
        "cache_key": geometry_digest,
        "cache_key_kind": "geometry_digest",
        "tile_size_um": tile_size_um,
        "tile_url_template": (
            f"/api/v1/runs/{run_id}/layout/tiles/{{layer}}/{{z}}/{{x}}/{{y}}.png"
            f"?geometry_digest={geometry_digest}"
            if geometry_digest
            else None
        ),
        "status": "lazy_pending" if geometry_digest else "waiting_for_layout",
        "first_open_progress": "正在渲染 tiles" if geometry_digest else None,
        "attempts_available": attempts,
        "attempt_selector": True,
        "note": "缓存 key = GDS geometry_digest；首开懒加载渲染，切换 attempt 平滑过渡",
    }
    return {
        "run_id": run_id,
        "latest_seq": state.last_seq,
        "status": "ready" if geometry_digest else "no_layout_yet",
        "geometry_digest": geometry_digest,
        "gds_uri": gds_uri,
        "layout_artifact": selected,
        "layout_meta": collected["layout_meta"],
        "layer_file": pdk_lyp.as_posix() if pdk_lyp else None,
        "layers": layers,
        "layer_precedence": ["pdk", "project", "session"],
        "drc": {
            "violations": violations,
            "count": len(violations),
            "grouped_by_rule": {
                rule: [item for item in violations if item["rule_id"] == rule]
                for rule in sorted({item["rule_id"] for item in violations})
            },
            "zoom_aggregation": ["heat_grid", "cluster_badge", "polygon"],
            "view_presets": ["metal_layers", "standard_cells", "power_grid", "drc_heatmap"],
        },
        "netlist": {
            "cells": list(collected["cells"].values()),
            "cross_reference_ready": bool(collected["cells"]),
            "note": "点击单元可显示模块名/端口/实例并反查 RTL（基础交叉定位）",
        },
        "tile_plan": tile_plan,
        "renderer": renderer,
        "coordinate_policy": {
            "unit": "um",
            "storage": "geometry_um",
            "pixel_persistence_forbidden": True,
            "note": "违例与版图坐标一律以 µm/几何存储，禁止屏幕像素持久化",
        },
        "comparable_key": {
            "keys": ["design_revision", "pdk", "rule_set", "run_digest"],
            "ab_comparison": ["sync_pan_zoom", "side_by_side", "xor_overlay", "diff_flash"],
        },
    }
