import { useEffect, useMemo, useState } from "react";
import { fetchLayout } from "./api";
import type { LayoutProjection, LayoutViolation } from "./types";

interface LayoutViewProps {
  runId: string;
  refreshToken: number;
}

function bbox(violation: LayoutViolation): [number, number, number, number] | null {
  const geometry = violation.geometry;
  if (geometry.type !== "bbox") return null;
  const keys = ["x_min", "y_min", "x_max", "y_max"] as const;
  if (keys.some((key) => typeof geometry[key] !== "number")) return null;
  return [
    geometry.x_min as number,
    geometry.y_min as number,
    geometry.x_max as number,
    geometry.y_max as number,
  ];
}

export default function LayoutView({ runId, refreshToken }: LayoutViewProps) {
  const [layout, setLayout] = useState<LayoutProjection | null>(null);
  const [selectedViolation, setSelectedViolation] = useState<LayoutViolation | null>(null);
  const [selectedCell, setSelectedCell] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchLayout(runId)
      .then((payload) => {
        if (!active) return;
        setLayout(payload);
        setSelectedViolation(payload.drc.violations[0] ?? null);
        setSelectedCell(payload.netlist.cells[0] ?? null);
        setError(null);
      })
      .catch((caught) => {
        if (!active) return;
        setError(caught instanceof Error ? caught.message : String(caught));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [runId, refreshToken]);

  const bounds = useMemo(() => {
    if (!layout) return null;
    const boxes = layout.drc.violations
      .map((violation) => bbox(violation))
      .filter((item): item is [number, number, number, number] => item !== null);
    if (boxes.length === 0) return null;
    const xMin = Math.min(...boxes.map((item) => item[0]));
    const yMin = Math.min(...boxes.map((item) => item[1]));
    const xMax = Math.max(...boxes.map((item) => item[2]));
    const yMax = Math.max(...boxes.map((item) => item[3]));
    return {
      xMin,
      yMin,
      width: Math.max(xMax - xMin, 1),
      height: Math.max(yMax - yMin, 1),
    };
  }, [layout]);

  if (loading) return <p className="panel-message">Loading layout…</p>;
  if (error) return <p className="panel-error">{error}</p>;
  if (!layout) return <p className="panel-message">No layout projection.</p>;

  return (
    <section className="layout-panel">
      <div className="panel-toolbar">
        <span>geometry_digest {layout.geometry_digest ?? "—"}</span>
        <span>renderer {layout.renderer.authority}</span>
        <span>tile cache key {layout.tile_plan.cache_key ?? "—"}</span>
        <span>{layout.tile_plan.status}</span>
        {layout.tile_plan.first_open_progress && (
          <em>{layout.tile_plan.first_open_progress}</em>
        )}
      </div>
      {layout.status !== "ready" && (
        <p className="panel-message">尚无版图产物；KLayout 服务端渲染将在 S6+ 按需懒加载。</p>
      )}
      <div className="layout-grid">
        <div className="layout-viewport">
          <h3>DRC 叠加（µm/几何坐标，禁止像素持久化）</h3>
          {bounds ? (
            <svg
              role="img"
              aria-label="DRC violations in micrometer coordinates"
              viewBox={`${bounds.xMin} ${bounds.yMin} ${bounds.width} ${bounds.height}`}
              className="layout-svg"
            >
              {layout.drc.violations.map((violation, index) => {
                const box = bbox(violation);
                if (!box) return null;
                return (
                  <rect
                    key={`${violation.rule_id}-${index}`}
                    x={box[0]}
                    y={box[1]}
                    width={Math.max(box[2] - box[0], 0.1)}
                    height={Math.max(box[3] - box[1], 0.1)}
                    className={
                      selectedViolation === violation
                        ? "drc-mark drc-mark-selected"
                        : "drc-mark"
                    }
                    onClick={() => setSelectedViolation(violation)}
                  />
                );
              })}
            </svg>
          ) : (
            <p className="panel-message">没有可绘制的 µm 几何 DRC 违例。</p>
          )}
          <p className="coordinate-note">{layout.coordinate_policy.note}</p>
          <p className="renderer-note">{layout.renderer.note}</p>
        </div>
        <div className="layout-side">
          <h3>DRC 列表（{layout.drc.count}）</h3>
          <ul className="drc-list">
            {layout.drc.violations.map((violation, index) => (
              <li key={`${violation.rule_id}-${index}`}>
                <button
                  type="button"
                  className={
                    selectedViolation === violation ? "active" : ""
                  }
                  onClick={() => setSelectedViolation(violation)}
                >
                  {violation.rule_id} · {violation.layer} · {violation.severity}
                </button>
              </li>
            ))}
          </ul>
          {selectedViolation && (
            <div className="violation-detail" data-rule-id={selectedViolation.rule_id}>
              <strong>{selectedViolation.rule_id}</strong>
              <div>layer {selectedViolation.layer}</div>
              <div>cell {selectedViolation.cell_path ?? "—"}</div>
              <div>geometry {JSON.stringify(selectedViolation.geometry)}</div>
              <div>message {selectedViolation.message}</div>
              <div>checksum {selectedViolation.checksum ?? "—"}</div>
            </div>
          )}
          <h3>图层（.lyp 三层覆盖）</h3>
          <ul className="layer-list">
            {layout.layers.slice(0, 50).map((layer) => (
              <li
                key={layer.key}
                data-layer-key={layer.key}
                data-origin={layer.origin}
              >
                <span
                  className="layer-swatch"
                  style={{ background: layer.fill_color ?? layer.frame_color ?? "transparent" }}
                />
                {layer.key} · {layer.name} · {layer.origin}
              </li>
            ))}
          </ul>
          <h3>网表 / 单元交叉定位</h3>
          {layout.netlist.cells.length === 0 ? (
            <p className="panel-message">{layout.netlist.note}</p>
          ) : (
            <ul className="cell-list">
              {layout.netlist.cells.map((cell, index) => (
                <li key={`${String(cell.name)}-${index}`}>
                  <button type="button" onClick={() => setSelectedCell(cell)}>
                    {String(cell.name ?? cell.module ?? "cell")}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {selectedCell && (
            <pre className="cell-detail">
              {JSON.stringify(selectedCell, null, 2)}
            </pre>
          )}
        </div>
      </div>
    </section>
  );
}
