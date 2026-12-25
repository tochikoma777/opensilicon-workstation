import { useCallback, useEffect, useState } from "react";
import { fetchReview, openGate, submitReview } from "./api";
import type { AnnotationAnchor, ReviewProjection } from "./types";

interface ReviewViewProps {
  runId: string;
  refreshToken: number;
}

interface PendingAnnotation {
  id: string;
  artifact_ref: string;
  anchor: AnnotationAnchor;
  selected_text: string;
  comment: string;
  kind: "error" | "suggestion" | "question";
  created_by: string;
}

interface PendingResponse {
  annotation_id: string;
  status: "fixed" | "unable" | "needs_human";
  response: string;
}

function anchorLabel(anchor: AnnotationAnchor): string {
  if (anchor.type === "line_range") {
    return `L${anchor.start}-${anchor.end}`;
  }
  return `node:${anchor.node_id}`;
}

export default function ReviewView({ runId, refreshToken }: ReviewViewProps) {
  const [review, setReview] = useState<ReviewProjection | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [openingGate, setOpeningGate] = useState<string | null>(null);
  const [gate, setGate] = useState("G1");
  const [decision, setDecision] = useState("comment");
  const [comment, setComment] = useState("");
  const [artifactRef, setArtifactRef] = useState("spec.md");
  const [anchorType, setAnchorType] = useState<"line_range" | "node">(
    "line_range",
  );
  const [startLine, setStartLine] = useState("1");
  const [endLine, setEndLine] = useState("1");
  const [nodeId, setNodeId] = useState("S0");
  const [selectedText, setSelectedText] = useState("");
  const [annotationComment, setAnnotationComment] = useState("");
  const [annotationKind, setAnnotationKind] = useState<
    "error" | "suggestion" | "question"
  >("error");
  const [pendingAnnotations, setPendingAnnotations] = useState<
    PendingAnnotation[]
  >([]);
  const [responseDirective, setResponseDirective] = useState("");
  const [responseStatus, setResponseStatus] = useState<
    "fixed" | "unable" | "needs_human"
  >("fixed");
  const [responseText, setResponseText] = useState("");
  const [pendingResponses, setPendingResponses] = useState<PendingResponse[]>(
    [],
  );

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const nextReview = await fetchReview(runId);
      setReview(nextReview);
      const activeGate = ["G1", "G2", "G3", "G4", "G5"].find((gateId) =>
        ["WAITING_REVIEW", "IN_REVIEW", "CHANGES_REQUESTED"].includes(
          nextReview.gates[gateId]?.status ?? "",
        ),
      );
      if (activeGate) setGate(activeGate);
      setError(null);
    } catch (caught) {
      setReview(null);
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setLoading(false);
    }
  }, [runId]);

  useEffect(() => {
    void load();
  }, [load, refreshToken]);

  const addAnnotation = () => {
    const id = `cmt-${pendingAnnotations.length + 1}-${Date.now()}`;
    const anchor: AnnotationAnchor =
      anchorType === "line_range"
        ? {
            type: "line_range",
            start: Number.parseInt(startLine, 10) || 1,
            end: Number.parseInt(endLine, 10) || 1,
          }
        : { type: "node", node_id: nodeId };
    setPendingAnnotations((items) => [
      ...items,
      {
        id,
        artifact_ref: artifactRef,
        anchor,
        selected_text: selectedText,
        comment: annotationComment,
        kind: annotationKind,
        created_by: "human",
      },
    ]);
    setAnnotationComment("");
    setSelectedText("");
  };

  const addResponse = () => {
    if (!responseDirective || !responseText.trim()) return;
    setPendingResponses((items) => [
      ...items,
      {
        annotation_id: responseDirective,
        status: responseStatus,
        response: responseText,
      },
    ]);
    setResponseText("");
  };

  const handleOpenGate = async (gateId: string) => {
    setOpeningGate(gateId);
    try {
      const result = await openGate(runId, gateId);
      setReview(result.review);
      setGate(gateId);
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setOpeningGate(null);
    }
  };

  const submit = async () => {
    setSubmitting(true);
    try {
      const result = await submitReview(runId, {
        gate,
        decision,
        comment,
        annotations: pendingAnnotations,
        agent_responses: pendingResponses,
      });
      setReview(result.review);
      setPendingAnnotations([]);
      setPendingResponses([]);
      setComment("");
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSubmitting(false);
    }
  };

  if (loading && !review) return <p className="panel-message">Loading review…</p>;
  if (error && !review) return <p className="panel-error">{error}</p>;
  if (!review) return <p className="panel-message">No review projection.</p>;

  return (
    <section className="review-panel">
      <div className="review-binding">
        <strong>Binding</strong>
        <code>revision={review.binding.revision_digest ?? "—"}</code>
        <code>dag={review.binding.dag_revision ?? "—"}</code>
        <code>policy={review.binding.policy_revision ?? "—"}</code>
        <span>latest_seq {review.latest_seq}</span>
      </div>
      {error && <p className="panel-error">{error}</p>}

      <div className="card-grid">
        {Object.entries(review.gates).map(([gateId, state]) => (
          <article key={gateId} className="review-card" data-gate={gateId}>
            <h3>{gateId}</h3>
            <p>
              {state.status}
              {state.approval_expired ? " · approval expired" : ""}
            </p>
            {state.stale_reason && (
              <p className="muted">{state.stale_reason}</p>
            )}
            {state.status === "PENDING" && (
              <button
                type="button"
                data-open-gate={gateId}
                disabled={openingGate === gateId}
                onClick={() => void handleOpenGate(gateId)}
              >
                {openingGate === gateId ? "打开中…" : `打开闸门 ${gateId}`}
              </button>
            )}
          </article>
        ))}
      </div>

      <section className="review-composer">
        <h2>审查决策</h2>
        <div className="form-row">
          <label>
            Gate
            <select
              data-testid="review-gate-select"
              value={gate}
              onChange={(event) => setGate(event.target.value)}
            >
              {["G1", "G2", "G3", "G4", "G5"].map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </label>
          <label>
            Decision
            <select
              data-testid="review-decision"
              value={decision}
              onChange={(event) => setDecision(event.target.value)}
            >
              <option value="approve">批准并继续</option>
              <option value="approve_with_concern">批准但记录疑虑</option>
              <option value="request_changes">请求变更</option>
              <option value="comment">记录疑虑</option>
            </select>
          </label>
        </div>
        <label className="form-wide">
          审查意见
          <textarea
            data-testid="review-comment"
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            rows={2}
          />
        </label>
      </section>

      <section className="annotation-builder">
        <h2>结构化批注（@agent 开头为指令性反馈）</h2>
        <div className="form-row">
          <label>
            artifact_ref
            <input
              data-testid="annotation-artifact-ref"
              value={artifactRef}
              onChange={(event) => setArtifactRef(event.target.value)}
            />
          </label>
          <label>
            Anchor
            <select
              value={anchorType}
              onChange={(event) =>
                setAnchorType(event.target.value as "line_range" | "node")
              }
            >
              <option value="line_range">line_range</option>
              <option value="node">node</option>
            </select>
          </label>
          {anchorType === "line_range" ? (
            <>
              <label>
                start
                <input
                  type="number"
                  min={1}
                  value={startLine}
                  onChange={(event) => setStartLine(event.target.value)}
                />
              </label>
              <label>
                end
                <input
                  type="number"
                  min={1}
                  value={endLine}
                  onChange={(event) => setEndLine(event.target.value)}
                />
              </label>
            </>
          ) : (
            <label>
              node_id
              <select
                value={nodeId}
                onChange={(event) => setNodeId(event.target.value)}
              >
                {["S0", "S1", "S2", "S3", "S4", "S5"].map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            kind
            <select
              value={annotationKind}
              onChange={(event) =>
                setAnnotationKind(
                  event.target.value as "error" | "suggestion" | "question",
                )
              }
            >
              <option value="error">error</option>
              <option value="suggestion">suggestion</option>
              <option value="question">question</option>
            </select>
          </label>
        </div>
        <div className="form-row">
          <label className="form-wide">
            selected_text
            <input
              data-testid="annotation-selected-text"
              value={selectedText}
              onChange={(event) => setSelectedText(event.target.value)}
            />
          </label>
          <label className="form-wide">
            comment
            <input
              data-testid="annotation-comment"
              value={annotationComment}
              onChange={(event) => setAnnotationComment(event.target.value)}
            />
          </label>
          <button type="button" data-testid="add-annotation" onClick={addAnnotation}>
            添加批注
          </button>
        </div>
        {pendingAnnotations.length > 0 && (
          <ul className="pending-list">
            {pendingAnnotations.map((item) => (
              <li key={item.id}>
                {item.id} · {item.artifact_ref} · {anchorLabel(item.anchor)} ·{" "}
                {item.comment}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="feedback-pairs">
        <h2>反馈 → 回应配对</h2>
        {review.pairs.length === 0 ? (
          <p className="muted">尚无 @agent 指令。</p>
        ) : (
          <ul className="pair-list">
            {review.pairs.map((pair) => (
              <li
                key={pair.directive.annotation_id}
                className={pair.answered ? "pair-answered" : "pair-unanswered"}
              >
                <div>
                  <strong>{pair.directive.annotation_id}</strong> ·{" "}
                  {pair.directive.file} ·{" "}
                  {pair.directive.lines
                    ? `L${pair.directive.lines[0]}-${pair.directive.lines[1]}`
                    : `node:${pair.directive.node_id ?? "?"}`}
                </div>
                <div>{pair.directive.comment}</div>
                {pair.answered && pair.response ? (
                  <div className="agent-response">
                    Agent 回应 [{pair.response.status}]：{pair.response.response}
                  </div>
                ) : (
                  <div className="unanswered">未回应（红色标记）</div>
                )}
              </li>
            ))}
          </ul>
        )}
        {review.unanswered_directives.length > 0 && (
          <div className="response-builder">
            <h3>记录 Agent 回应</h3>
            <div className="form-row">
              <label>
                directive
                <select
                  data-testid="agent-directive-select"
                  value={responseDirective}
                  onChange={(event) => setResponseDirective(event.target.value)}
                >
                  <option value="">选择未回应批注</option>
                  {review.unanswered_directives.map((id) => (
                    <option key={id} value={id}>
                      {id}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                status
                <select
                  data-testid="agent-response-status"
                  value={responseStatus}
                  onChange={(event) =>
                    setResponseStatus(
                      event.target.value as "fixed" | "unable" | "needs_human",
                    )
                  }
                >
                  <option value="fixed">fixed</option>
                  <option value="unable">unable</option>
                  <option value="needs_human">needs_human</option>
                </select>
              </label>
              <label className="form-wide">
                response
                <input
                  data-testid="agent-response-text"
                  value={responseText}
                  onChange={(event) => setResponseText(event.target.value)}
                />
              </label>
              <button type="button" data-testid="add-agent-response" onClick={addResponse}>
                添加回应
              </button>
            </div>
          </div>
        )}
        {pendingResponses.length > 0 && (
          <ul className="pending-list">
            {pendingResponses.map((item) => (
              <li key={`${item.annotation_id}-${item.status}`}>
                {item.annotation_id} → [{item.status}] {item.response}
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="submit-row">
        <button type="button" data-testid="submit-review" disabled={submitting} onClick={() => void submit()}>
          {submitting ? "提交中…" : "提交审查"}
        </button>
      </div>

      <section className="review-history">
        <h2>审查历史</h2>
        <table className="data-table">
          <thead>
            <tr>
              <th>seq</th>
              <th>gate</th>
              <th>decision</th>
              <th>actor</th>
              <th>comment</th>
            </tr>
          </thead>
          <tbody>
            {review.reviews.map((item) => (
              <tr key={`${item.run_seq}-${item.event_type}`}>
                <td>{item.run_seq}</td>
                <td>{item.gate}</td>
                <td>{item.decision}</td>
                <td>{item.actor}</td>
                <td>{item.comment}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {review.approval_expired.length > 0 && (
        <section className="review-expired">
          <h2>已失效批准</h2>
          <ul>
            {review.approval_expired.map((item) => (
              <li key={`${item.run_seq}-${item.gate}`}>
                #{item.run_seq} {item.gate} · {item.reason}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="review-annotations">
        <h2>批注</h2>
        <ul>
          {review.annotations.map((item) => (
            <li key={item.id}>
              #{item.run_seq} {item.id} · {item.artifact_ref} ·{" "}
              {anchorLabel(item.anchor)} · {item.kind}
              {item.is_agent_directive ? " · @agent" : ""} · {item.comment}
            </li>
          ))}
        </ul>
      </section>
    </section>
  );
}
