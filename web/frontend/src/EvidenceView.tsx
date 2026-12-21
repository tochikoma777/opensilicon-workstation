import { useEffect, useState } from "react";
import { exportEvidence, fetchEvidence } from "./api";
import type { EvidenceProjection } from "./types";

interface EvidenceViewProps {
  runId: string;
  refreshToken: number;
}

export default function EvidenceView({ runId, refreshToken }: EvidenceViewProps) {
  const [evidence, setEvidence] = useState<EvidenceProjection | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedClaimId, setSelectedClaimId] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportResult, setExportResult] = useState<Record<string, unknown> | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchEvidence(runId)
      .then((payload) => {
        if (!active) return;
        setEvidence(payload);
        setSelectedClaimId(payload.claims[0]?.id ?? null);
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

  const handleExport = async () => {
    setExporting(true);
    setExportError(null);
    try {
      const result = await exportEvidence(runId);
      setExportResult(result as unknown as Record<string, unknown>);
    } catch (caught) {
      setExportError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setExporting(false);
    }
  };

  if (loading) return <p className="panel-message">Loading evidence…</p>;
  if (error) return <p className="panel-error">{error}</p>;
  if (!evidence) return <p className="panel-message">No evidence projection.</p>;
  const selected = evidence.claims.find((item) => item.id === selectedClaimId) ?? null;

  return (
    <section className="evidence-panel" aria-labelledby="evidence-heading">
      <div className="panel-toolbar">
        <h2 id="evidence-heading">Evidence 自证屏</h2>
        <span className="badge" data-badge="self-evidence">
          S: {evidence.badges.display.S}
        </span>
        <span className="badge" data-badge="reproducibility">
          R: {evidence.badges.display.R}
        </span>
        <button type="button" onClick={() => void handleExport()} disabled={exporting}>
          {exporting ? "导出中…" : "导出离线证据包"}
        </button>
      </div>
      <p className="truth-note">
        {evidence.note}（真值来源：{evidence.truth_source}）
      </p>
      <div className="evidence-grid">
        <div>
          <h3>四段式结论卡（{evidence.claims.length}）</h3>
          {evidence.claims.length === 0 ? (
            <p className="panel-message">尚无结论事件；仅展示空态，不生成真值。</p>
          ) : (
            <ul className="claim-list">
              {evidence.claims.map((claim) => (
                <li key={claim.id}>
                  <button
                    type="button"
                    className={selectedClaimId === claim.id ? "active" : ""}
                    onClick={() => setSelectedClaimId(claim.id)}
                  >
                    {claim.statement}
                  </button>
                </li>
              ))}
            </ul>
          )}
          <h3>SHA-256 清单（{evidence.sha256_manifest.length}）</h3>
          <ul className="checksum-list">
            {evidence.sha256_manifest.map((entry) => (
              <li key={`${entry.uri}-${entry.sha256}`}>
                <code>{entry.sha256}</code> {entry.uri}
              </li>
            ))}
          </ul>
          <h3>CI 自动批准可见性</h3>
          <p data-actor-visible={evidence.actor_ci_bot_visible ? "true" : "false"}>
            {evidence.actor_ci_bot_visible
              ? "actor=ci-bot 记录已可见（不伪装为 human）"
              : "未记录 actor=ci-bot 批准"}
          </p>
          <ul>
            {evidence.ci_bot_approvals.map((item) => (
              <li key={`${item.gate}-${item.run_seq}`}>
                {item.label} · gate={item.gate} · seq={item.run_seq}
              </li>
            ))}
          </ul>
        </div>
        <aside className="drawer evidence-drawer" aria-label="Evidence detail drawer">
          <h3>结论详情</h3>
          {selected ? (
            <dl>
              <dt>声明</dt>
              <dd>{selected.statement}</dd>
              <dt>依据</dt>
              <dd>{selected.basis}</dd>
              <dt>验证</dt>
              <dd>{selected.verification}</dd>
              <dt>边界</dt>
              <dd>{selected.boundary}</dd>
              <dt>证据引用</dt>
              <dd>
                <code>{JSON.stringify(selected.evidence_refs)}</code>
              </dd>
            </dl>
          ) : (
            <p className="panel-message">选择一条结论查看四段式详情。</p>
          )}
          <h3>发布状态</h3>
          <p data-publishable={evidence.publishable ? "true" : "false"}>
            {evidence.publishable ? "可发布" : "不可发布（失败 Run 仍可导出）"}
          </p>
          <ul className="publish-blockers">
            {evidence.publish_blockers.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
          <p>{evidence.publish_rule}</p>
          {exportResult && (
            <div className="export-result">
              <h4>离线包已生成（断网可核验）</h4>
              <p>
                <code>{String(exportResult.package)}</code>
              </p>
              <p>sha256: <code>{String(exportResult.package_sha256)}</code></p>
              <p>offline_ready: {String(exportResult.offline_ready)}</p>
            </div>
          )}
          {exportError && <p className="panel-error">{exportError}</p>}
        </aside>
      </div>
    </section>
  );
}
