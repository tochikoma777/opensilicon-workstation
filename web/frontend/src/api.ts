import type {
  ArtifactsResponse,
  FlowProjection,
  LogsResponse,
} from "./types";

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} while loading ${url}`);
  }
  return (await response.json()) as T;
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

export function runSocketUrl(runId: string, lastSeq: number): string {
  const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
  const query = new URLSearchParams({ last_seq: String(lastSeq) });
  return `${scheme}//${window.location.host}/ws/runs/${encodeURIComponent(runId)}?${query.toString()}`;
}
