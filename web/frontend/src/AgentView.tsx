import { useCallback, useEffect, useState } from "react";
import { fetchAgent } from "./api";
import type { AgentProjection } from "./types";

interface AgentViewProps {
  runId: string;
  refreshToken: number;
}

function shortDigest(value: string | null): string {
  if (!value) return "—";
  return value.length > 18 ? `${value.slice(0, 10)}…${value.slice(-6)}` : value;
}

function tokenText(value: number | null): string {
  return value === null || value === undefined ? "—（未测量）" : String(value);
}

export default function AgentView({ runId, refreshToken }: AgentViewProps) {
  const [activity, setActivity] = useState<AgentProjection | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setActivity(await fetchAgent(runId));
      setError(null);
    } catch (caught) {
      setActivity(null);
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setLoading(false);
    }
  }, [runId]);

  useEffect(() => {
    void load();
  }, [load, refreshToken]);

  if (loading && !activity) return <p className="panel-message">Loading agent activity…</p>;
  if (error && !activity) return <p className="panel-error">{error}</p>;
  if (!activity) return <p className="panel-message">No agent projection.</p>;

  const summary = activity.summary;
  return (
    <section className="agent-panel">
      {error && <p className="panel-error">{error}</p>}
      <div className="metric-cards">
        <article className="metric-card">
          <span>Invocations</span>
          <strong>{summary.invocation_count}</strong>
        </article>
        <article className="metric-card">
          <span>Succeeded</span>
          <strong>{summary.succeeded_count}</strong>
        </article>
        <article className="metric-card">
          <span>Degraded / Failure</span>
          <strong>{summary.degraded_count}</strong>
        </article>
        <article className="metric-card">
          <span>Total tokens</span>
          <strong>{summary.total_tokens}</strong>
          <small>
            prompt {summary.total_prompt_tokens} · completion{" "}
            {summary.total_completion_tokens}
          </small>
        </article>
        <article className="metric-card">
          <span>Cost est</span>
          <strong>{summary.total_cost_est}</strong>
        </article>
      </div>
      <p className="muted">{summary.cost_note}</p>

      <h2>Agent 调用（只读事件投影）</h2>
      {activity.invocations.length === 0 ? (
        <p className="muted">尚无 AgentInvocation。</p>
      ) : (
        <div className="invocation-list">
          {activity.invocations.map((item) => (
            <article
              key={`${item.run_seq}-${item.invocation_id}`}
              className={`invocation-card status-${item.status}`}
            >
              <header>
                <strong>
                  #{item.run_seq} · {item.agent} · {item.stage}
                </strong>
                <span className="badge">{item.status}</span>
                {item.degraded && (
                  <span className="badge badge-warning">degraded manual</span>
                )}
              </header>
              <dl className="invocation-grid">
                <dt>provider / model</dt>
                <dd>
                  {item.provider} / {item.model}
                </dd>
                <dt>temperature / seed</dt>
                <dd>
                  {item.temperature} / {item.seed}
                </dd>
                <dt>tokens</dt>
                <dd>
                  prompt {tokenText(item.prompt_tokens)} · completion{" "}
                  {tokenText(item.completion_tokens)}
                </dd>
                <dt>cost_est</dt>
                <dd>{item.cost_est === null ? "—（未测量）" : item.cost_est}</dd>
                <dt>prompt</dt>
                <dd>
                  v{item.prompt_version} ·{" "}
                  <code title={item.prompt_template_hash}>
                    {shortDigest(item.prompt_template_hash)}
                  </code>
                </dd>
                <dt>context</dt>
                <dd>
                  <code title={item.context_digest}>
                    {shortDigest(item.context_digest)}
                  </code>
                </dd>
                <dt>output</dt>
                <dd>
                  <code title={item.output_digest ?? undefined}>
                    {shortDigest(item.output_digest)}
                  </code>
                </dd>
                <dt>tool_schema</dt>
                <dd>{item.tool_schema_version}</dd>
              </dl>
              {item.failure_reason && (
                <p className="failure-reason">
                  降级/失败原因：{item.failure_reason}
                </p>
              )}
            </article>
          ))}
        </div>
      )}

      <h2>上下文构建与裁剪</h2>
      {activity.contexts.length === 0 ? (
        <p className="muted">尚无上下文构建记录。</p>
      ) : (
        <table className="data-table">
          <thead>
            <tr>
              <th>seq</th>
              <th>agent</th>
              <th>stage</th>
              <th>provider</th>
              <th>model</th>
              <th>tokens by layer</th>
              <th>total</th>
              <th>context digest</th>
            </tr>
          </thead>
          <tbody>
            {activity.contexts.map((item) => (
              <tr key={`${item.run_seq}-${item.invocation_id}`}>
                <td>{item.run_seq}</td>
                <td>{item.agent}</td>
                <td>{item.stage}</td>
                <td>{item.provider}</td>
                <td>{item.model}</td>
                <td>
                  {Object.entries(item.tokens_by_layer)
                    .map(([layer, tokens]) => `${layer}:${tokens}`)
                    .join(" · ")}
                </td>
                <td>{item.total_tokens}</td>
                <td>
                  <code title={item.context_digest}>
                    {shortDigest(item.context_digest)}
                  </code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {activity.context_trims.length > 0 && (
        <div className="context-trims">
          <h3>上下文裁剪记录</h3>
          <ul>
            {activity.context_trims.flatMap((item) =>
              item.trimmed.map((trim) => (
                <li key={`${item.run_seq}-${trim.layer}-${trim.id}`}>
                  #{item.run_seq} {item.agent} 丢弃 {trim.layer}/{trim.id}（
                  {trim.tokens} tokens，{trim.reason}）
                </li>
              )),
            )}
          </ul>
        </div>
      )}

      <h2>工具调用</h2>
      {activity.tool_calls.length === 0 ? (
        <p className="muted">尚无工具调用。</p>
      ) : (
        <table className="data-table">
          <thead>
            <tr>
              <th>seq</th>
              <th>agent</th>
              <th>tool</th>
              <th>请求</th>
              <th>策略判断</th>
              <th>结果</th>
            </tr>
          </thead>
          <tbody>
            {activity.tool_calls.map((item) => (
              <tr key={`${item.run_seq}-${item.invocation_id}`}>
                <td>{item.run_seq}</td>
                <td>{item.agent}</td>
                <td>{String(item.tool_call.tool ?? "—")}</td>
                <td>
                  <code>{JSON.stringify(item.tool_call)}</code>
                </td>
                <td>{item.result.allowed ? "允许" : `拒绝：${item.result.code ?? ""}`}</td>
                <td>{item.result.reason ?? item.result.path ?? "allowed"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h2>Schema 校验</h2>
      {activity.schema_validations.length === 0 ? (
        <p className="muted">尚无 SchemaValidated 事件。</p>
      ) : (
        <ul>
          {activity.schema_validations.map((item) => (
            <li key={`${item.run_seq}-${item.attempt}`}>
              #{item.run_seq} {item.agent} attempt {item.attempt} ·{" "}
              {item.valid ? "通过" : "失败"} · {item.schema}
            </li>
          ))}
        </ul>
      )}

      {summary.failures.length > 0 && (
        <section className="agent-failures">
          <h2>失败与降级原因</h2>
          <ul>
            {summary.failures.map((item) => (
              <li key={`${item.run_seq}-${item.invocation_id}`}>
                #{item.run_seq} {item.agent} · {item.status} · {item.reason}
              </li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}
