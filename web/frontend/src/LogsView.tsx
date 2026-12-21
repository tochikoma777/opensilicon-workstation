import { useCallback, useEffect, useRef, useState } from "react";
import { fetchLogs, runSocketUrl } from "./api";
import type { LogEntry } from "./types";

interface LogsViewProps {
  runId: string;
  refreshToken: number;
}

function mergeEntries(
  previous: LogEntry[],
  incoming: LogEntry[],
): LogEntry[] {
  const bySeq = new Map<number, LogEntry>();
  for (const entry of previous) bySeq.set(entry.run_seq, entry);
  for (const entry of incoming) bySeq.set(entry.run_seq, entry);
  return [...bySeq.values()].sort((left, right) => left.run_seq - right.run_seq);
}

function logLevelKey(runId: string): string {
  return `osw:logs:v1:${runId}`;
}

function loadLogLevel(runId: string): string {
  try {
    const parsed = JSON.parse(
      window.localStorage.getItem(logLevelKey(runId)) ?? "null",
    ) as { version?: number; level?: string } | null;
    if (
      parsed?.version === 1 &&
      parsed.level &&
      ["all", "debug", "info", "warning", "error"].includes(parsed.level)
    ) {
      return parsed.level;
    }
  } catch {
    // structurally incompatible state: drop
  }
  return "all";
}

export default function LogsView({ runId, refreshToken }: LogsViewProps) {
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const [lastSeq, setLastSeq] = useState(0);
  const [latestSeq, setLatestSeq] = useState(0);
  const [level, setLevel] = useState("all");
  const [error, setError] = useState<string | null>(null);
  const [socketState, setSocketState] = useState("disconnected");
  const lastSeqRef = useRef(0);
  const retryTimer = useRef<number | null>(null);
  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    setLevel(loadLogLevel(runId));
  }, [runId]);

  useEffect(() => {
    try {
      window.localStorage.setItem(
        logLevelKey(runId),
        JSON.stringify({ version: 1, level }),
      );
    } catch {
      // ignore storage errors
    }
  }, [runId, level]);

  const catchUp = useCallback(async () => {
    try {
      const data = await fetchLogs(runId, lastSeqRef.current);
      lastSeqRef.current = data.latest_seq;
      setLastSeq(data.latest_seq);
      setLatestSeq(data.latest_seq);
      setEntries((previous) => mergeEntries(previous, data.entries));
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }, [runId]);

  useEffect(() => {
    let active = true;
    let socket: WebSocket | null = null;
    setEntries([]);
    setLastSeq(0);
    setLatestSeq(0);
    lastSeqRef.current = 0;
    const connect = () => {
      if (!active) return;
      setSocketState("reconnecting");
      void catchUp().then(() => {
        if (!active) return;
        socket = new WebSocket(runSocketUrl(runId, lastSeqRef.current));
        socket.onopen = () => {
          if (active) setSocketState("connected");
        };
        socket.onmessage = () => {
          if (active) void catchUp();
        };
        socket.onerror = () => {
          if (active) setSocketState("error");
        };
        socket.onclose = () => {
          if (!active) return;
          setSocketState("disconnected");
          setRetryCount((value) => value + 1);
          retryTimer.current = window.setTimeout(connect, 2000);
        };
      });
    };
    void connect();
    return () => {
      active = false;
      if (retryTimer.current !== null) window.clearTimeout(retryTimer.current);
      socket?.close();
    };
  }, [runId, refreshToken, catchUp]);

  const visibleEntries =
    level === "all"
      ? entries
      : entries.filter(
          (entry) => entry.kind === "attempt_boundary" || entry.level === level,
        );

  return (
    <section className="logs-panel">
      <div className="panel-toolbar">
        <label>
          级别
          <select value={level} onChange={(event) => setLevel(event.target.value)}>
            <option value="all">all</option>
            <option value="debug">debug</option>
            <option value="info">info</option>
            <option value="warning">warning</option>
            <option value="error">error</option>
          </select>
        </label>
        <span data-testid="last-seq">last_seq {lastSeq}</span>
        <span>latest_seq {latestSeq}</span>
        <span>ws {socketState}</span>
        <span>retries {retryCount}</span>
        <button type="button" onClick={() => void catchUp()}>
          last_seq 补齐
        </button>
      </div>
      {error && <p className="panel-error">{error}</p>}
      <ol className="log-list">
        {visibleEntries.map((entry) => (
          <li
            key={`${entry.run_seq}-${entry.kind}`}
            className={`log-entry log-${entry.kind} level-${entry.level}`}
            data-seq={entry.run_seq}
          >
            <span className="log-seq">#{entry.run_seq}</span>
            <span className="log-time">{entry.ts}</span>
            <span className="log-node">{entry.node_id ?? "run"}</span>
            <span className="log-level">{entry.level}</span>
            <span className="log-message">
              {entry.kind === "attempt_boundary" ? (
                <strong>{entry.message}</strong>
              ) : (
                entry.message
              )}
            </span>
          </li>
        ))}
      </ol>
      {visibleEntries.length === 0 && (
        <p className="panel-message">No log entries after last_seq.</p>
      )}
    </section>
  );
}
