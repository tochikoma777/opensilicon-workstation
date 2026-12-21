import { useEffect, useState } from "react";
import { fetchTraceability } from "./api";
import type { TraceabilityProjection } from "./types";

interface TraceabilityViewProps {
  runId: string;
  refreshToken: number;
}

export default function TraceabilityView({ runId, refreshToken }: TraceabilityViewProps) {
  const [trace, setTrace] = useState<TraceabilityProjection | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchTraceability(runId)
      .then((payload) => {
        if (!active) return;
        setTrace(payload);
        setSelectedEdge(payload.edges[0]?.run_seq ?? null);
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

  const downloadCsv = () => {
    if (!trace) return;
    const blob = new Blob([trace.exports.csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${runId}-traceability.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  if (loading) return <p className="panel-message">Loading traceability…</p>;
  if (error) return <p className="panel-error">{error}</p>;
  if (!trace) return <p className="panel-message">No traceability projection.</p>;
  const selected = trace.edges.find((edge) => edge.run_seq === selectedEdge) ?? null;

  return (
    <section className="trace-panel" aria-labelledby="trace-heading">
      <div className="panel-toolbar">
        <h2 id="trace-heading">Traceability 可追溯矩阵</h2>
        <button type="button" onClick={downloadCsv} disabled={!trace.edges.length}>
          导出双向矩阵 CSV
        </button>
        <span>需求 {trace.requirements.length}</span>
        <span>测试 {trace.tests.length}</span>
        <span>边 {trace.edges.length}</span>
      </div>
      <p className="truth-note">{trace.coverage_note}</p>
      {trace.empty_reason && <p className="panel-message">{trace.empty_reason}</p>}
      <div className="trace-grid">
        <div>
          <h3>追踪边</h3>
          <ul className="trace-edge-list">
            {trace.edges.map((edge) => (
              <li key={`${edge.src}-${edge.dst}-${edge.run_seq}`}>
                <button
                  type="button"
                  className={selectedEdge === edge.run_seq ? "active" : ""}
                  onClick={() => setSelectedEdge(edge.run_seq)}
                >
                  {edge.src} → {edge.dst} · {edge.relation}
                </button>
              </li>
            ))}
          </ul>
          <h3>双向断链</h3>
          <dl>
            <dt>无测试的需求</dt>
            <dd>{trace.gaps.requirements_without_tests.join(", ") || "无"}</dd>
            <dt>无需求的测试</dt>
            <dd>{trace.gaps.tests_without_requirements.join(", ") || "无"}</dd>
            <dt>无需求的边</dt>
            <dd>{trace.gaps.edges_without_requirement.join(", ") || "无"}</dd>
            <dt>Waiver / 过期结果</dt>
            <dd>
              {trace.waivers.length} waiver · {trace.stale_results.length} stale
            </dd>
          </dl>
        </div>
        <aside className="drawer trace-drawer" aria-label="Trace edge detail drawer">
          <h3>追踪详情</h3>
          {selected ? (
            <dl>
              <dt>源</dt>
              <dd>{selected.src}</dd>
              <dt>目标</dt>
              <dd>{selected.dst}</dd>
              <dt>关系</dt>
              <dd>{selected.relation}</dd>
              <dt>version_digest</dt>
              <dd><code>{selected.version_digest ?? "—"}</code></dd>
              <dt>创建者</dt>
              <dd>{selected.created_by ?? "—"}</dd>
            </dl>
          ) : (
            <p className="panel-message">选择一条追踪边查看详情。</p>
          )}
        </aside>
      </div>
    </section>
  );
}
