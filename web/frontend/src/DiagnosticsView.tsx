import { useEffect, useState } from "react";
import { fetchDiagnostics } from "./api";
import type { DiagnosisRecord, DiagnosisSuggestedAction } from "./types";

interface DiagnosticsViewProps {
  runId: string;
  refreshToken: number;
}

function ActionButton({ action }: { action: DiagnosisSuggestedAction }) {
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  return (
    <span className="suggested-action">
      {!pending ? (
        <button type="button" onClick={() => setPending(true)}>
          {action.label}（需二次确认）
        </button>
      ) : (
        <span className="confirm-row">
          <strong>确认执行 {action.action}？</strong>
          <button
            type="button"
            onClick={() => {
              setPending(false);
              setResult(`已记录意图（需人工确认后执行）：${action.action}`);
            }}
          >
            确认
          </button>
          <button type="button" onClick={() => setPending(false)}>
            取消
          </button>
        </span>
      )}
      {result && <span className="action-result">{result}</span>}
    </span>
  );
}

function DiagnosisCard({ diagnosis }: { diagnosis: DiagnosisRecord }) {
  return (
    <article
      className={`diagnosis-card level-${diagnosis.level.toLowerCase()}`}
      data-diagnosis-id={diagnosis.diagnosis_id}
      data-level={diagnosis.level}
      data-category={diagnosis.category}
    >
      <header>
        <span className="diagnosis-level">{diagnosis.level}</span>
        <span>{diagnosis.stage}</span>
        <strong>{diagnosis.summary}</strong>
        <span className="diagnosis-recorded">
          {diagnosis.recorded ? "已记录事件" : "自动投影（未记录事件）"}
        </span>
      </header>
      {diagnosis.noise_context && (
        <div className="noise-conclusion">
          <p>
            噪声结论：<strong>{diagnosis.noise_context.conclusion}</strong>
          </p>
          <p>
            T 来源：
            {String(diagnosis.noise_context.T_source.method ?? "uncalibrated")} · n_runs=
            {String(diagnosis.noise_context.T_source.n_runs ?? "—")} · seed=
            {String(diagnosis.noise_context.T_source.seed_set_ref ?? "—")}
          </p>
        </div>
      )}
      <p className="diagnosis-error">{diagnosis.error}</p>
      <ol>
        {diagnosis.causes.map((cause, index) => (
          <li key={`${cause.cause}-${index}`}>
            可能原因：{cause.cause}（概率 {cause.probability}）
          </li>
        ))}
      </ol>
      <ul>
        {diagnosis.steps.map((step, index) => (
          <li key={`${step}-${index}`}>{step}</li>
        ))}
      </ul>
      <div className="suggested-actions">
        {diagnosis.suggested_actions.map((action) => (
          <ActionButton key={action.id} action={action} />
        ))}
      </div>
      <details>
        <summary>日志尾部 {diagnosis.log_tail.length} 行</summary>
        <pre className="log-tail">
          {diagnosis.log_tail
            .map(
              (entry) =>
                `#${entry.run_seq ?? "—"} [${entry.level}] ${entry.node_id ?? "run"} ${entry.message}`,
            )
            .join("\n")}
        </pre>
      </details>
    </article>
  );
}

export default function DiagnosticsView({ runId, refreshToken }: DiagnosticsViewProps) {
  const [diagnoses, setDiagnoses] = useState<DiagnosisRecord[]>([]);
  const [failedStages, setFailedStages] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchDiagnostics(runId)
      .then((payload) => {
        if (!active) return;
        setDiagnoses(payload.diagnoses);
        setFailedStages(payload.failed_stages);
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

  return (
    <section className="diagnostics-panel">
      {loading && <p className="panel-message">Loading diagnostics…</p>}
      {error && <p className="panel-error">{error}</p>}
      {!loading && !error && (
        <>
          <div className="panel-toolbar">
            <span>失败/阻塞阶段：{failedStages.length ? failedStages.join(", ") : "无"}</span>
          </div>
          {diagnoses.length === 0 && (
            <p className="panel-message">当前没有失败阶段诊断。</p>
          )}
          {diagnoses.map((diagnosis) => (
            <DiagnosisCard
              key={`${diagnosis.diagnosis_id}-${diagnosis.stage}-${diagnosis.run_seq ?? "auto"}`}
              diagnosis={diagnosis}
            />
          ))}
        </>
      )}
    </section>
  );
}
