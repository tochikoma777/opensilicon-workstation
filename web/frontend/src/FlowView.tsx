import { useEffect, useRef, useState } from "react";
import type { FlowNode, FlowProjection } from "./types";

interface FlowViewProps {
  flow: FlowProjection | null;
  loading: boolean;
  error: string | null;
  onSelectNode?: (node: FlowNode) => void;
  onAdvance?: () => void;
  actionBusy?: boolean;
  actionError?: string | null;
}

interface EdgePath {
  id: string;
  label: string;
  d: string;
}

function statusClass(status: string): string {
  return `status-${status.toLowerCase().replace(/_/g, "-")}`;
}

function statusMarker(status: string): string {
  if (status === "SUCCEEDED") return "OK";
  if (status === "FAILED" || status === "EXPIRED") return "!";
  if (status === "RUNNING" || status === "IN_REVIEW") return "~";
  if (status === "STALE") return "S";
  if (status === "WAITING_REVIEW") return "?";
  if (status === "SKIPPED") return "-";
  return ".";
}

function NodeCard({
  node,
  checkpoints,
  registerRef,
  onSelect,
}: {
  node: FlowNode;
  checkpoints: FlowNode[];
  registerRef: (id: string, element: HTMLElement | null) => void;
  onSelect?: (node: FlowNode) => void;
}) {
  const classes = [
    "flow-node",
    node.kind === "gate" ? "gate-node" : "stage-node",
    node.display_kind === "evidence" ? "evidence-node" : "",
    statusClass(node.status),
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <article
      ref={(element) => registerRef(node.id, element)}
      className={classes}
      data-node-id={node.id}
      data-status={node.status}
      data-mode={node.mode ?? ""}
      data-display-kind={node.display_kind}
      role="button"
      tabIndex={0}
      aria-label={`${node.id} ${node.title} ${node.status}`}
      onClick={() => onSelect?.(node)}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onSelect?.(node);
        }
      }}
    >
      <div className="node-content">
        <div className="node-heading">
          <span className="node-id">{node.id}</span>
          <span className="status-marker" aria-hidden="true">
            {statusMarker(node.status)}
          </span>
        </div>
        <div className="node-title">{node.title}</div>
        <div className="node-status">
          {node.status.replace(/_/g, " ")}
          {node.attempt > 0 ? ` · attempt ${node.attempt}` : ""}
        </div>
        {node.progress_anchor?.anchor && (
          <div className="node-progress">
            {node.progress_anchor.anchor}
            {typeof node.progress_anchor.percent === "number"
              ? ` ${node.progress_anchor.percent}%`
              : ""}
          </div>
        )}
        {node.stale_reason && (
          <div className="node-stale-reason">{node.stale_reason}</div>
        )}
        {checkpoints.map((checkpoint) => (
          <div
            key={checkpoint.id}
            ref={(element) => registerRef(checkpoint.id, element)}
            className={`checkpoint-node ${statusClass(checkpoint.status)}`}
            data-node-id={checkpoint.id}
            data-status={checkpoint.status}
          >
            {checkpoint.id} · {checkpoint.status}
          </div>
        ))}
      </div>
    </article>
  );
}

export default function FlowView({
  flow,
  loading,
  error,
  onSelectNode,
  onAdvance,
  actionBusy,
  actionError,
}: FlowViewProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const nodeRefs = useRef<Record<string, HTMLElement | null>>({});
  const [paths, setPaths] = useState<EdgePath[]>([]);
  const [viewMode, setViewMode] = useState<"full" | "grouped" | "mini">("full");

  const registerRef = (id: string, element: HTMLElement | null) => {
    nodeRefs.current[id] = element;
  };

  useEffect(() => {
    if (!flow) {
      setPaths([]);
      return;
    }
    const update = () => {
      const container = containerRef.current;
      if (!container) return;
      const containerRect = container.getBoundingClientRect();
      const next: EdgePath[] = [];
      for (const edge of flow.back_edges) {
        const source = nodeRefs.current[edge.from];
        const target = nodeRefs.current[edge.to];
        if (!source || !target) continue;
        const sourceRect = source.getBoundingClientRect();
        const targetRect = target.getBoundingClientRect();
        const x1 = sourceRect.left + sourceRect.width / 2 - containerRect.left;
        const y1 = sourceRect.top - containerRect.top;
        const x2 = targetRect.left + targetRect.width / 2 - containerRect.left;
        const y2 = targetRect.bottom - containerRect.top;
        const lift = Math.min(y1, y2) - 48;
        next.push({
          id: edge.id,
          label: edge.label,
          d: `M ${x1} ${y1} C ${x1} ${lift}, ${x2} ${lift}, ${x2} ${y2}`,
        });
      }
      setPaths(next);
    };
    update();
    const observer = new ResizeObserver(update);
    if (containerRef.current) observer.observe(containerRef.current);
    window.addEventListener("resize", update);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", update);
    };
  }, [flow]);

  if (loading) return <p className="panel-message">Loading flow…</p>;
  if (error) return <p className="panel-error">{error}</p>;
  if (!flow) return <p className="panel-message">No flow projection.</p>;

  const checkpointsByParent = new Map<string, FlowNode[]>();
  for (const node of flow.nodes) {
    if (node.display_kind === "checkpoint" && node.parent_id) {
      const list = checkpointsByParent.get(node.parent_id) ?? [];
      list.push(node);
      checkpointsByParent.set(node.parent_id, list);
    }
  }
  const visibleNodes = flow.nodes.filter(
    (node) => node.display_kind !== "checkpoint",
  );
  const stageCount = flow.nodes.filter(
    (node) => node.display_kind === "stage",
  ).length;
  const gateCount = flow.nodes.filter((node) => node.kind === "gate").length;

  return (
    <section className="flow-panel">
      {actionError && <p className="panel-error" role="alert">{actionError}</p>}
      <div className="flow-summary">
        <span>{stageCount} Stage</span>
        <span>{gateCount} Gate</span>
        <span>{flow.back_edges.length} 回边</span>
        <span>latest_seq {flow.latest_seq}</span>
        {onAdvance && (
          <button type="button" disabled={actionBusy} onClick={onAdvance}>
            {actionBusy ? "执行中…" : "执行下一阶段"}
          </button>
        )}
        <button
          type="button"
          className={viewMode === "full" ? "active" : ""}
          onClick={() => setViewMode("full")}
        >
          完整
        </button>
        <button
          type="button"
          className={viewMode === "grouped" ? "active" : ""}
          onClick={() => setViewMode("grouped")}
        >
          分组视图
        </button>
        <button
          type="button"
          className={viewMode === "mini" ? "active" : ""}
          onClick={() => setViewMode("mini")}
        >
          迷你视图
        </button>
      </div>
      {viewMode === "mini" ? (
        <div className="flow-mini">
          {flow.groups.map((group) => {
            const nodes = visibleNodes.filter((node) => node.group === group.id);
            const active = nodes.filter((node) =>
              ["RUNNING", "WAITING_REVIEW", "IN_REVIEW", "FAILED", "BLOCKED"].includes(
                node.status,
              ),
            );
            const pending = nodes.filter((node) =>
              ["PENDING", "STALE"].includes(node.status),
            ).length;
            return (
              <div key={group.id} className={`mini-group group-${group.id}`}>
                <strong>{group.label}</strong>
                <div className="mini-stats">
                  活跃 {active.length} · 待办 {pending}
                </div>
                <div className="mini-active">
                  {active.map((node) => `${node.id}:${node.status}`).join(" · ") || "—"}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <>
          <div className="flow-groups">
            {flow.groups.map((group) => (
              <div key={group.id} className={`group-pill group-${group.id}`}>
                {group.label} · {group.range}
              </div>
            ))}
          </div>
          <div className="flow-canvas" ref={containerRef}>
            <svg className="back-edges-overlay" aria-label="Controlled back edges">
              {paths.map((path) => (
                <path
                  key={path.id}
                  d={path.d}
                  data-edge-id={path.id}
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeDasharray="6 5"
                >
                  <title>{path.label}</title>
                </path>
              ))}
            </svg>
            {viewMode === "grouped" ? (
              <div className="flow-grouped-sections">
                {flow.groups.map((group) => (
                  <section key={group.id} className="flow-group-section">
                    <h3>
                      {group.label} · {group.range}
                    </h3>
                    <div className="flow-grid">
                      {visibleNodes
                        .filter((node) => node.group === group.id)
                        .map((node) => (
                          <NodeCard
                            key={node.id}
                            node={node}
                            checkpoints={checkpointsByParent.get(node.id) ?? []}
                            registerRef={registerRef}
                            onSelect={onSelectNode}
                          />
                        ))}
                    </div>
                  </section>
                ))}
              </div>
            ) : (
              <div className="flow-grid">
                {visibleNodes.map((node) => (
                  <NodeCard
                    key={node.id}
                    node={node}
                    checkpoints={checkpointsByParent.get(node.id) ?? []}
                    registerRef={registerRef}
                    onSelect={onSelectNode}
                  />
                ))}
              </div>
            )}
          </div>
        </>
      )}
      <aside className="back-edge-list">
        <h3>回边（仅可视化）</h3>
        <p>{flow.back_edge_note}</p>
        <ul>
          {flow.back_edges.map((edge) => (
            <li key={edge.id} data-edge-id={edge.id}>
              <span>{edge.label}</span>
              <span>{edge.enabled ? "enabled" : "M2"}</span>
            </li>
          ))}
        </ul>
      </aside>
    </section>
  );
}
