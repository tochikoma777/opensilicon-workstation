export interface ProgressAnchor {
  anchor: string | null;
  percent: number | null;
  message: string;
  run_seq: number;
}

export interface FlowNode {
  id: string;
  title: string;
  kind: "stage" | "gate";
  display_kind: "stage" | "gate" | "checkpoint" | "evidence";
  parent_id: string | null;
  group: string;
  status: string;
  attempt: number;
  scheduled: boolean;
  stale_reason: string | null;
  progress_anchor: ProgressAnchor | null;
  approval: Record<string, unknown> | null;
  approval_expired: boolean;
  dependencies: string[];
  skippable: boolean;
}

export interface BackEdge {
  id: string;
  label: string;
  from: string;
  to: string;
  enabled: boolean;
}

export interface FlowGroup {
  id: string;
  label: string;
  range: string;
}

export interface FlowProjection {
  run_id: string;
  manifest_digest: string | null;
  binding: Record<string, string>;
  started: boolean;
  cancel_requested: boolean;
  cancel_reason: string | null;
  complete_succeeded: boolean;
  latest_seq: number;
  nodes: FlowNode[];
  groups: FlowGroup[];
  back_edges: BackEdge[];
  back_edge_note: string;
}

export interface LogEntry {
  kind: "log" | "event" | "attempt_boundary";
  message: string;
  level: string;
  node_id: string | null;
  attempt: number | null;
  run_seq: number;
  ts: string;
  actor: string;
  event_type: string;
  anchor?: string | null;
  stream?: string;
  payload?: Record<string, unknown>;
}

export interface LogsResponse {
  run_id: string;
  last_seq: number;
  latest_seq: number;
  has_more: boolean;
  entries: LogEntry[];
  attempt_bounds: Array<{
    run_seq: number;
    node_id: string | null;
    attempt: number;
    reason: string;
  }>;
}

export interface Artifact {
  kind: string;
  uri: string;
  sha256: string;
  geometry_digest: string | null;
  size: number | null;
  producer: string | null;
  inputs: unknown[];
  node_id: string | null;
  run_seq: number;
  attempt: number | null;
}

export interface ArtifactsResponse {
  run_id: string;
  artifacts: Artifact[];
  latest_seq: number;
}
