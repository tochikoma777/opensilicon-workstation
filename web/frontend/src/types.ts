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
  mode?: string | null;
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

export interface InputMapping {
  s0_mode?: string;
  s1_mode?: string;
  path_preview?: string;
  start_node?: string;
  skipped_nodes?: Array<{ node_id: string; reason: string }>;
  warnings?: string[];
  rationale?: string[];
  user_source_readonly?: boolean;
  validate_degraded?: boolean;
  [key: string]: unknown;
}

export interface FlowProjection {
  run_id: string;
  manifest_digest: string | null;
  binding: Record<string, string>;
  input_mapping?: InputMapping | null;
  s0_mode?: string | null;
  s1_mode?: string | null;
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

export interface CompareMetric {
  metric: string;
  baseline: number | null;
  current: number | null;
  delta: number | null;
  unit?: string | null;
  threshold?: number | null;
  direction: string;
  result: string;
  class: string;
  noise_T: {
    T_low: number;
    T_high: number;
    seed_set_ref?: string | null;
  } | null;
  comparison_allowed: boolean;
  display_verdict: string;
  reason?: string;
}

export interface CompareAttempt {
  node_id: string;
  attempt: number;
  status: string | null;
  metrics: Record<string, Record<string, unknown>>;
}

export interface CompareProjection {
  run_id: string;
  other_run_id: string | null;
  mode: string;
  stage: string | null;
  comparable: boolean;
  comparability: {
    baseline: Record<string, unknown>;
    current: Record<string, unknown>;
    keys: string[];
    note: string;
  };
  noise_profile: Record<string, unknown> | null;
  T_calibrated: boolean;
  better_worse_allowed: boolean;
  forbidden_verdicts: string[];
  metrics: CompareMetric[];
  attempts: CompareAttempt[];
  markdown: string;
  latest_seq: number;
}

export interface DiagnosisSuggestedAction {
  id: string;
  label: string;
  action: string;
  params?: Record<string, unknown>;
  requires_confirmation: boolean;
}

export interface DiagnosisRecord {
  diagnosis_id: string;
  stage: string;
  level: string;
  category: string;
  summary: string;
  error: string;
  causes: Array<{ cause: string; probability: number }>;
  steps: string[];
  suggested_actions: DiagnosisSuggestedAction[];
  log_tail: Array<{
    message: string;
    level: string;
    node_id?: string | null;
    run_seq?: number | null;
  }>;
  noise_context: {
    within_noise: boolean;
    conclusion: string;
    primary_summary?: string;
    T_source: Record<string, unknown>;
    criteria?: Array<Record<string, unknown>>;
  } | null;
  recorded: boolean;
  run_seq?: number | null;
  ts?: string | null;
}

export interface DiagnosticsProjection {
  run_id: string;
  latest_seq: number;
  diagnoses: DiagnosisRecord[];
  failed_stages: string[];
  error_anchors: Array<Record<string, unknown>>;
  noise_profile: Record<string, unknown> | null;
  suggested_actions_require_confirmation: boolean;
}

export interface LayoutLayer {
  key: string;
  layer: number | null;
  datatype: number | null;
  name: string;
  source?: string;
  visible: boolean;
  transparent: boolean;
  frame_color: string | null;
  fill_color: string | null;
  line_style: string | null;
  origin: string;
  overridden?: boolean;
  overridden_origins?: string[];
}

export interface LayoutViolation {
  rule_id: string;
  severity: string;
  layer: string;
  cell_path: string | null;
  geometry: Record<string, unknown>;
  message: string;
  tool: string;
  run_id: string;
  checksum: string | null;
}

export interface LayoutProjection {
  run_id: string;
  latest_seq: number;
  status: string;
  geometry_digest: string | null;
  gds_uri: string | null;
  layout_artifact: Record<string, unknown> | null;
  layer_file: string | null;
  layers: LayoutLayer[];
  layer_precedence: string[];
  drc: {
    violations: LayoutViolation[];
    count: number;
    grouped_by_rule: Record<string, LayoutViolation[]>;
    zoom_aggregation: string[];
    view_presets: string[];
  };
  netlist: {
    cells: Array<Record<string, unknown>>;
    cross_reference_ready: boolean;
    note: string;
  };
  tile_plan: {
    lazy: boolean;
    render_on_open_only: boolean;
    trigger_stage: string;
    cache_key: string | null;
    cache_key_kind: string;
    tile_size_um: number;
    tile_url_template: string | null;
    status: string;
    first_open_progress: string | null;
    attempts_available: number[];
    attempt_selector: boolean;
  };
  renderer: {
    authority: string;
    adapter: string;
    tool: string;
    container_image: string;
    image_digest: string;
    wasm: { role: string; authoritative: boolean };
    note: string;
  };
  coordinate_policy: {
    unit: string;
    storage: string;
    pixel_persistence_forbidden: boolean;
    note: string;
  };
  comparable_key: Record<string, unknown>;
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


export interface EvidenceClaim {
  id: string;
  statement: string;
  basis: string;
  verification: string;
  boundary: string;
  evidence_refs: Array<Record<string, unknown>>;
  status?: string | null;
  actor?: string | null;
}

export interface EvidenceProjection {
  run_id: string;
  latest_seq: number;
  manifest_digest: string | null;
  binding: Record<string, string>;
  claims: EvidenceClaim[];
  cards: EvidenceClaim[];
  badges: {
    self_evidence_level: string | null;
    reproducibility_level: string | null;
    display: { S: string; R: string };
    source: string | null;
    note: string;
    replayable_vs_bit_reproducible: Record<string, string>;
    four_equivalence_layers: string[];
    triple_criterion: string;
  };
  sha256_manifest: Array<{
    uri: string;
    sha256: string;
    kind?: string | null;
    geometry_digest?: string | null;
  }>;
  artifact_count: number;
  checksum_manifest_entries: number;
  ci_bot_approvals: Array<{
    gate: string | null;
    decision: string | null;
    actor: string;
    run_seq: number;
    ts: string;
    visible: boolean;
    label: string;
  }>;
  actor_ci_bot_visible: boolean;
  failed_run_exportable: boolean;
  export_allowed: boolean;
  publishable: boolean;
  publish_blockers: string[];
  publish_rule: string;
  ui_is_truth: boolean;
  truth_source: string;
  note: string;
}

export interface TraceabilityProjection {
  run_id: string;
  latest_seq: number;
  requirements: Array<{ id: string; text: string; version_digest: string | null }>;
  tests: Array<{ id: string; result: string | null }>;
  edges: Array<{
    src: string;
    dst: string;
    relation: string;
    version_digest: string | null;
    created_by: string | null;
    run_seq: number;
  }>;
  gaps: {
    requirements_without_tests: string[];
    tests_without_requirements: string[];
    edges_without_requirement: string[];
    note: string;
  };
  waivers: Array<Record<string, unknown>>;
  stale_results: Array<Record<string, unknown>>;
  exports: { csv: string; json_available: boolean };
  empty_reason: string | null;
  coverage_note: string;
  ui_is_truth: boolean;
}
