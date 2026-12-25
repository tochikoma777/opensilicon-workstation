import type {
  AgentProjection,
  ArtifactsResponse,
  CompareProjection,
  DiagnosticsProjection,
  EvidenceProjection,
  FlowProjection,
  LayoutProjection,
  LogsResponse,
  ReviewProjection,
  TraceabilityProjection,
} from "./types";

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} while loading ${url}`);
  }
  return (await response.json()) as T;
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": `ui-${Date.now()}-${Math.random().toString(16).slice(2)}`,
    },
    body: JSON.stringify(body),
  });
  const payload = (await response.json()) as T & {
    code?: string;
    message?: string;
  };
  if (!response.ok) {
    throw new Error(
      payload.code
        ? `${payload.code}: ${payload.message ?? "request failed"}`
        : `HTTP ${response.status} while posting ${url}`,
    );
  }
  return payload;
}

export function fetchFlow(runId: string): Promise<FlowProjection> {
  return getJson(`/api/v1/runs/${encodeURIComponent(runId)}/flow`);
}

export interface RunCreatePayload {
  run_id?: string;
  requirement?: string;
  spec?: string;
  rtl?: string;
  skip_s0?: boolean;
  skip_s1?: boolean;
  skip_s0_reason?: string;
  skip_s1_reason?: string;
}

export interface RunCreateResult {
  created: boolean;
  run_id: string;
  manifest_digest: string;
  binding: Record<string, string>;
  input_mapping: Record<string, unknown>;
  flow: FlowProjection;
  workspace: string;
  execution_boundary: string;
}

export function previewInputMapping(
  payload: RunCreatePayload,
): Promise<Record<string, unknown>> {
  return postJson("/api/v1/input-mapping", {
    has_requirement: Boolean(payload.requirement?.trim()),
    has_spec: Boolean(payload.spec?.trim()),
    has_rtl: Boolean(payload.rtl?.trim()),
    skip_s0: Boolean(payload.skip_s0),
    skip_s1: Boolean(payload.skip_s1),
    skip_s0_reason: payload.skip_s0_reason,
    skip_s1_reason: payload.skip_s1_reason,
  });
}

export function createRun(payload: RunCreatePayload): Promise<RunCreateResult> {
  return postJson("/api/v1/runs", payload);
}

export function startRun(runId: string): Promise<{ run_id: string; flow: FlowProjection }> {
  return postJson(`/api/v1/runs/${encodeURIComponent(runId)}/start`, {});
}

export function openGate(
  runId: string,
  gateId: string,
): Promise<{ run_id: string; gate: string; flow: FlowProjection; review: ReviewProjection }> {
  return postJson(
    `/api/v1/runs/${encodeURIComponent(runId)}/gates/${encodeURIComponent(gateId)}/open`,
    {},
  );
}

export function executeStage(
  runId: string,
  nodeId: string,
  payload: Record<string, unknown> = {},
): Promise<{
  run_id: string;
  node_id: string;
  status: string;
  flow: FlowProjection;
}> {
  return postJson(
    `/api/v1/runs/${encodeURIComponent(runId)}/stages/${encodeURIComponent(nodeId)}/execute`,
    payload,
  );
}

export function fetchLogs(runId: string, lastSeq: number): Promise<LogsResponse> {
  const query = new URLSearchParams({ last_seq: String(lastSeq) });
  return getJson(
    `/api/v1/runs/${encodeURIComponent(runId)}/logs?${query.toString()}`,
  );
}

export function fetchArtifacts(runId: string): Promise<ArtifactsResponse> {
  return getJson(`/api/v1/runs/${encodeURIComponent(runId)}/artifacts`);
}

export function fetchReview(runId: string): Promise<ReviewProjection> {
  return getJson(`/api/v1/runs/${encodeURIComponent(runId)}/review`);
}

export function submitReview(
  runId: string,
  payload: Record<string, unknown>,
): Promise<{ created: boolean; review: ReviewProjection }> {
  return postJson(
    `/api/v1/runs/${encodeURIComponent(runId)}/reviews`,
    payload,
  );
}

export function fetchAgent(runId: string): Promise<AgentProjection> {
  return getJson(`/api/v1/runs/${encodeURIComponent(runId)}/agent`);
}

export function fetchCompare(
  runId: string,
  otherRun: string | null,
  nodeId: string | null,
): Promise<CompareProjection> {
  const query = new URLSearchParams();
  if (otherRun && otherRun.trim()) query.set("other_run", otherRun.trim());
  if (nodeId && nodeId.trim()) query.set("node_id", nodeId.trim());
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return getJson(`/api/v1/runs/${encodeURIComponent(runId)}/compare${suffix}`);
}

export function compareMarkdownUrl(
  runId: string,
  otherRun: string | null,
  nodeId: string | null,
): string {
  const query = new URLSearchParams({ format: "markdown" });
  if (otherRun && otherRun.trim()) query.set("other_run", otherRun.trim());
  if (nodeId && nodeId.trim()) query.set("node_id", nodeId.trim());
  return `/api/v1/runs/${encodeURIComponent(runId)}/compare?${query.toString()}`;
}

export function fetchDiagnostics(runId: string): Promise<DiagnosticsProjection> {
  return getJson(`/api/v1/runs/${encodeURIComponent(runId)}/diagnostics`);
}

export function fetchLayout(runId: string): Promise<LayoutProjection> {
  return getJson(`/api/v1/runs/${encodeURIComponent(runId)}/layout`);
}

export function runSocketUrl(runId: string, lastSeq: number): string {
  const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
  const query = new URLSearchParams({ last_seq: String(lastSeq) });
  return `${scheme}//${window.location.host}/ws/runs/${encodeURIComponent(runId)}?${query.toString()}`;
}


export function fetchEvidence(runId: string): Promise<EvidenceProjection> {
  return getJson(`/api/v1/runs/${encodeURIComponent(runId)}/evidence`);
}

export function exportEvidence(
  runId: string,
): Promise<{
  status: string;
  bundle_dir: string;
  package: string;
  package_sha256: string;
  size_bytes: number;
  publishable: boolean;
  publish_blockers: string[];
  offline_ready: boolean;
}> {
  return postJson(
    `/api/v1/runs/${encodeURIComponent(runId)}/evidence/export`,
    {},
  );
}

export function fetchTraceability(runId: string): Promise<TraceabilityProjection> {
  return getJson(`/api/v1/runs/${encodeURIComponent(runId)}/traceability`);
}
