import { useCallback, useEffect, useState } from "react";
import { fetchFlow } from "./api";
import ArtifactsView from "./ArtifactsView";
import FlowView from "./FlowView";
import LogsView from "./LogsView";
import type { FlowProjection } from "./types";

type Tab = "flow" | "logs" | "artifacts";

function initialRunId(): string {
  return new URLSearchParams(window.location.search).get("run") ?? "run-1";
}

export default function App() {
  const [runId, setRunId] = useState(initialRunId);
  const [draftRunId, setDraftRunId] = useState(initialRunId);
  const [tab, setTab] = useState<Tab>("flow");
  const [refreshToken, setRefreshToken] = useState(0);
  const [flow, setFlow] = useState<FlowProjection | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadFlow = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchFlow(runId);
      setFlow(data);
      setError(null);
    } catch (caught) {
      setFlow(null);
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setLoading(false);
    }
  }, [runId]);

  useEffect(() => {
    void loadFlow();
  }, [loadFlow, refreshToken]);

  const applyRunId = () => {
    const next = draftRunId.trim();
    if (!next) return;
    setRunId(next);
    window.history.replaceState(null, "", `?run=${encodeURIComponent(next)}`);
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>OpenSilicon Workstation</h1>
          <p>M0 projections: Flow · Logs · Artifacts</p>
        </div>
        <div className="run-controls">
          <input
            aria-label="Run ID"
            value={draftRunId}
            onChange={(event) => setDraftRunId(event.target.value)}
          />
          <button type="button" onClick={applyRunId}>
            Load Run
          </button>
          <button
            type="button"
            onClick={() => setRefreshToken((value) => value + 1)}
          >
            Refresh
          </button>
        </div>
      </header>
      <nav className="tabs" aria-label="Screens">
        {(["flow", "logs", "artifacts"] as Tab[]).map((item) => (
          <button
            key={item}
            type="button"
            className={tab === item ? "active" : ""}
            onClick={() => setTab(item)}
          >
            {item[0].toUpperCase() + item.slice(1)}
          </button>
        ))}
      </nav>
      <main>
        {tab === "flow" && (
          <FlowView flow={flow} loading={loading} error={error} />
        )}
        {tab === "logs" && (
          <LogsView runId={runId} refreshToken={refreshToken} />
        )}
        {tab === "artifacts" && (
          <ArtifactsView runId={runId} refreshToken={refreshToken} />
        )}
      </main>
    </div>
  );
}
