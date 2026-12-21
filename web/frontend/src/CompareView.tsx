import { useEffect, useState } from "react";
import { compareMarkdownUrl, fetchCompare } from "./api";
import type { CompareMetric, CompareProjection } from "./types";

interface CompareViewProps {
  runId: string;
  refreshToken: number;
}

function noisePosition(metric: CompareMetric): number | null {
  if (!metric.noise_T || metric.delta === null) return null;
  const span = Math.max(Math.abs(metric.noise_T.T_low), Math.abs(metric.noise_T.T_high), 1e-9);
  return Math.max(-1.5, Math.min(1.5, metric.delta / span));
}

function verdictLabel(metric: CompareMetric): string {
  if (!metric.comparison_allowed) {
    if (metric.class === "noise") return "within_noise（灰）";
    return "unevaluated";
  }
  if (metric.display_verdict === "improved") return "改善";
  if (metric.display_verdict === "degraded") return "退化";
  return metric.display_verdict;
}

export default function CompareView({ runId, refreshToken }: CompareViewProps) {
  const [otherRun, setOtherRun] = useState("");
  const [nodeId, setNodeId] = useState("");
  const [data, setData] = useState<CompareProjection | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchCompare(runId, otherRun, nodeId)
      .then((payload) => {
        if (!active) return;
        setData(payload);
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
  }, [runId, otherRun, nodeId, refreshToken]);

  return (
    <section className="compare-panel">
      <div className="panel-toolbar">
        <label>
          对比 Run（留空=同 Run 跨 attempt）
          <input
            value={otherRun}
            onChange={(event) => setOtherRun(event.target.value)}
            placeholder="other-run-id"
          />
        </label>
        <label>
          阶段（可选）
          <input
            value={nodeId}
            onChange={(event) => setNodeId(event.target.value)}
            placeholder="S9"
          />
        </label>
        <a href={compareMarkdownUrl(runId, otherRun, nodeId)} download>
          导出 Markdown 对比报告
        </a>
      </div>
      {loading && <p className="panel-message">Loading compare…</p>}
      {error && <p className="panel-error">{error}</p>}
      {data && (
        <>
          <div className="compare-banners">
            <span data-testid="compare-mode">mode {data.mode}</span>
            <span>{data.comparable ? "可比" : "不可比"}</span>
            <span>{data.T_calibrated ? "T 已标定" : "T 未标定"}</span>
            {!data.T_calibrated && (
              <strong className="warning-banner">
                T 未标定：禁止展示「优于/劣于」，比较项一律 unevaluated
              </strong>
            )}
            {!data.comparable && (
              <strong className="warning-banner">
                可比键不一致（设计修订 / PDK / 规则集）：不可比
              </strong>
            )}
          </div>
          {data.attempts.length > 1 && (
            <div className="compare-attempts">
              尝试：
              {data.attempts.map((attempt) => (
                <span key={attempt.attempt} data-testid="compare-attempt">
                  attempt {attempt.attempt} · {attempt.status}
                </span>
              ))}
            </div>
          )}
          <table className="compare-table">
            <thead>
              <tr>
                <th>指标</th>
                <th>baseline</th>
                <th>current</th>
                <th>delta</th>
                <th>噪声带 T</th>
                <th>位置</th>
                <th>判定</th>
              </tr>
            </thead>
            <tbody>
              {data.metrics.map((metric) => {
                const pos = noisePosition(metric);
                return (
                  <tr
                    key={metric.metric}
                    data-metric={metric.metric}
                    data-verdict={metric.display_verdict}
                    data-class={metric.class}
                  >
                    <td>{metric.metric}</td>
                    <td>{metric.baseline ?? "—"}</td>
                    <td>{metric.current ?? "—"}</td>
                    <td>{metric.delta ?? "—"}</td>
                    <td>
                      {metric.noise_T
                        ? `[${metric.noise_T.T_low}, ${metric.noise_T.T_high}]`
                        : "uncalibrated"}
                    </td>
                    <td>
                      {pos === null ? (
                        "—"
                      ) : (
                        <span
                          className="noise-band"
                          title={`实测噪声 T = ±${metric.noise_T?.T_high}; 当前差异 = ${metric.delta}`}
                        >
                          <span className="noise-band-inner" />
                          <span
                            className={`noise-band-dot class-${metric.class}`}
                            style={{ left: `${(pos + 1.5) / 3 * 100}%` }}
                          />
                        </span>
                      )}
                    </td>
                    <td>
                      <span className={`verdict-badge class-${metric.class}`}>
                        {verdictLabel(metric)}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {data.metrics.length === 0 && (
            <p className="panel-message">暂无可对比指标（需先有 MetricRecorded 或阶段 metrics）。</p>
          )}
        </>
      )}
    </section>
  );
}
