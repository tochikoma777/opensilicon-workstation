import type {
  AgentProjection,
  ArtifactsResponse,
  FlowProjection,
  LogsResponse,
  ReviewProjection,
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

export function runSocketUrl(runId: string, lastSeq: number): string {
  const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
  const query = new URLSearchParams({ last_seq: String(lastSeq) });
  return `${scheme}//${window.location.host}/ws/runs/${encodeURIComponent(runId)}?${query.toString()}`;
}
