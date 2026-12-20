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

export type AnnotationAnchor =
  | { type: "line_range"; start: number; end: number }
  | { type: "node"; node_id: string };

export interface ReviewAnnotation {
  id: string;
  artifact_ref: string;
  anchor: AnnotationAnchor;
  selected_text: string;
  comment: string;
  kind: "error" | "suggestion" | "question";
  is_agent_directive: boolean;
  created_by: string;
  gate: string | null;
  run_seq: number;
  ts: string;
  actor: string;
}

export interface AgentDirective {
  annotation_id: string;
  file: string;
  lines: [number, number] | null;
  node_id: string | null;
  anchor: AnnotationAnchor;
  selected_text: string;
  comment: string;
}

export interface AgentResponse {
  annotation_id: string;
  status: "fixed" | "unable" | "needs_human";
  response: string;
  gate?: string | null;
  run_seq?: number;
}

export interface ReviewPair {
  directive: AgentDirective;
  response: AgentResponse | null;
  answered: boolean;
}

export interface ReviewDecision {
  kind: "decision" | "comment";
  event_type: string;
  gate: string | null;
  decision: string;
  comment: string;
  actor: string;
  binding: Record<string, string | null>;
  run_seq: number;
  ts: string;
}

export interface GateReviewState {
  status: string;
  approval: Record<string, unknown> | null;
  approval_expired: boolean;
  stale_reason: string | null;
}

export interface ReviewProjection {
  run_id: string;
  binding: Record<string, string>;
  latest_seq: number;
  reviews: ReviewDecision[];
  annotations: ReviewAnnotation[];
  agent_responses: AgentResponse[];
  agent_directives: AgentDirective[];
  pairs: ReviewPair[];
  unanswered_directives: string[];
  orphan_responses: AgentResponse[];
  approval_expired: Array<{
    gate: string | null;
    reason: string;
    run_seq: number;
    ts: string;
  }>;
  gates: Record<string, GateReviewState>;
}

export interface AgentContextRecord {
  run_seq: number;
  ts: string;
  actor: string;
  invocation_id: string;
  stage: string;
  agent: string;
  context_digest: string;
  tokens_by_layer: Record<string, number>;
  budgets: Record<string, number>;
  total_tokens: number;
  prompt_version: string;
  prompt_template_hash: string;
  provider: string;
  model: string;
  temperature: number;
  seed: number;
  feedback_round: number;
}

export interface ContextTrimRecord {
  run_seq: number;
  ts: string;
  actor: string;
  invocation_id: string;
  stage: string;
  agent: string;
  context_digest: string;
  trimmed: Array<{
    layer: string;
    id: string;
    tokens: number;
    reason: string;
    key: boolean;
  }>;
}

export interface AgentInvocation {
  run_seq: number;
  ts: string;
  actor: string;
  invocation_id: string;
  stage: string;
  agent: string;
  context_digest: string;
  provider: string;
  model: string;
  temperature: number;
  seed: number;
  prompt_version: string;
  prompt_template_hash: string;
  tool_schema_version: string;
  tool_calls: Array<Record<string, unknown>>;
  validation: Record<string, unknown>;
  output_digest: string | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  cost_est: number | null;
  status: string;
  degraded: boolean;
  failure_reason: string | null;
}

export interface ToolCallRecord {
  run_seq: number;
  ts: string;
  actor: string;
  invocation_id: string;
  stage: string;
  agent: string;
  tool_call: Record<string, unknown>;
  result: {
    allowed: boolean;
    tool?: string;
    code?: string;
    reason?: string;
    path?: string;
    command?: string[];
  };
}

export interface SchemaValidationRecord {
  run_seq: number;
  ts: string;
  actor: string;
  invocation_id: string;
  stage: string;
  agent: string;
  attempt: number;
  schema: string;
  valid: boolean;
  error: Record<string, unknown> | null;
}

export interface AgentProjection {
  run_id: string;
  latest_seq: number;
  contexts: AgentContextRecord[];
  context_trims: ContextTrimRecord[];
  invocations: AgentInvocation[];
  tool_calls: ToolCallRecord[];
  schema_validations: SchemaValidationRecord[];
  summary: {
    invocation_count: number;
    succeeded_count: number;
    degraded_count: number;
    total_prompt_tokens: number;
    total_completion_tokens: number;
    total_tokens: number;
    total_cost_est: number;
    cost_note: string;
    failures: Array<{
      invocation_id: string | null;
      stage: string | null;
      agent: string | null;
      status: string | null;
      degraded: boolean | null;
      reason: string | null;
      run_seq: number | null;
    }>;
  };
}
