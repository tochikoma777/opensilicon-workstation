import { useCallback, useEffect, useRef, useState } from "react";
import { fetchFlow } from "./api";
import AgentView from "./AgentView";
import ArtifactsView from "./ArtifactsView";
import CompareView from "./CompareView";
import DiagnosticsView from "./DiagnosticsView";
import FlowView from "./FlowView";
import LayoutView from "./LayoutView";
import LogsView from "./LogsView";
import ReviewView from "./ReviewView";
import type { FlowProjection } from "./types";

type Tab =
  | "flow"
  | "review"
  | "logs"
  | "artifacts"
  | "agent"
  | "compare"
  | "diagnostics"
  | "layout";

const TABS: Tab[] = [
  "flow",
  "review",
  "logs",
  "artifacts",
  "agent",
  "compare",
  "diagnostics",
  "layout",
];

interface UiState {
  version: number;
  tab: Tab;
}

interface AppNotification {
  id: string;
  message: string;
  ts: string;
  read: boolean;
}

function initialRunId(): string {
  return new URLSearchParams(window.location.search).get("run") ?? "run-1";
}

function storageKey(runId: string): string {
  return `osw:ui:v1:${runId}`;
}

function loadTab(runId: string): Tab {
  try {
    const raw = window.localStorage.getItem(storageKey(runId));
    if (!raw) return "flow";
    const parsed = JSON.parse(raw) as Partial<UiState>;
    if (parsed.version === 1 && parsed.tab && TABS.includes(parsed.tab)) {
      return parsed.tab;
    }
  } catch {
    // structurally incompatible or corrupt local state: drop silently
  }
  return "flow";
}

function saveTab(runId: string, tab: Tab): void {
  try {
    const state: UiState = { version: 1, tab };
    window.localStorage.setItem(storageKey(runId), JSON.stringify(state));
  } catch {
    // ignore storage quota / private mode errors
  }
}

export default function App() {
  const [runId, setRunId] = useState(initialRunId);
  const [draftRunId, setDraftRunId] = useState(initialRunId);
  const [tab, setTab] = useState<Tab>(() => loadTab(initialRunId()));
  const [refreshToken, setRefreshToken] = useState(0);
  const [flow, setFlow] = useState<FlowProjection | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [notifyOpen, setNotifyOpen] = useState(false);
  const [permission, setPermission] = useState<string>(
    typeof Notification !== "undefined" ? Notification.permission : "unsupported",
  );
  const previousStatuses = useRef<Record<string, string>>({});

  const loadFlow = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchFlow(runId);
      setFlow(data);
      const nextStatuses: Record<string, string> = {};
      const fresh: AppNotification[] = [];
      for (const node of data.nodes) {
        nextStatuses[node.id] = node.status;
        const previous = previousStatuses.current[node.id];
        if (
          previous !== undefined &&
          previous !== node.status &&
          (node.status === "FAILED" ||
            node.status === "WAITING_REVIEW" ||
            node.status === "BLOCKED")
        ) {
          const message = `${node.id} ${node.status}`;
          fresh.push({
            id: `${node.id}-${node.status}-${Date.now()}`,
            message,
            ts: new Date().toISOString(),
            read: false,
          });
          if (permission === "granted" && typeof Notification !== "undefined") {
            new Notification("OSW 状态变化", { body: message });
          }
        }
      }
      previousStatuses.current = nextStatuses;
      if (fresh.length > 0) {
        setNotifications((items) => [...fresh, ...items].slice(0, 50));
      }
      setError(null);
    } catch (caught) {
      setFlow(null);
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setLoading(false);
    }
  }, [runId, permission]);

  useEffect(() => {
    void loadFlow();
  }, [loadFlow, refreshToken]);

  useEffect(() => {
    saveTab(runId, tab);
  }, [runId, tab]);

  useEffect(() => {
    previousStatuses.current = {};
    setNotifications([]);
    setTab(loadTab(runId));
  }, [runId]);

  const applyRunId = () => {
    const next = draftRunId.trim();
    if (!next) return;
    setRunId(next);
    window.history.replaceState(null, "", `?run=${encodeURIComponent(next)}`);
  };

  const requestNotifications = async () => {
    if (typeof Notification === "undefined") {
      setPermission("unsupported");
      return;
    }
    try {
      const result = await Notification.requestPermission();
      setPermission(result);
    } catch {
      setPermission("denied");
    }
  };

  const unreadCount = notifications.filter((item) => !item.read).length;

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>OpenSilicon Workstation</h1>
          <p>
            M2 projections: Flow · Review · Logs · Artifacts · Agent · Compare ·
            Diagnostics · Layout
          </p>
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
          <button
            type="button"
            className="notify-button"
            onClick={() => setNotifyOpen((value) => !value)}
            aria-label="通知"
          >
            通知 {unreadCount > 0 ? `(${unreadCount})` : ""}
          </button>
          <button type="button" onClick={() => void requestNotifications()}>
            授权浏览器通知（{permission}）
          </button>
        </div>
      </header>
      {notifyOpen && (
        <aside className="notification-panel" aria-label="通知队列">
          {notifications.length === 0 ? (
            <p>暂无通知</p>
          ) : (
            <ul>
              {notifications.map((item) => (
                <li key={item.id} className={item.read ? "read" : "unread"}>
                  <span>{item.ts}</span> {item.message}
                </li>
              ))}
            </ul>
          )}
          {notifications.length > 0 && (
            <button
              type="button"
              onClick={() =>
                setNotifications((items) =>
                  items.map((item) => ({ ...item, read: true })),
                )
              }
            >
              全部标为已读
            </button>
          )}
        </aside>
      )}
      <nav className="tabs" aria-label="Screens">
        {TABS.map((item) => (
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
        {tab === "review" && (
          <ReviewView runId={runId} refreshToken={refreshToken} />
        )}
        {tab === "logs" && (
          <LogsView runId={runId} refreshToken={refreshToken} />
        )}
        {tab === "artifacts" && (
          <ArtifactsView runId={runId} refreshToken={refreshToken} />
        )}
        {tab === "agent" && (
          <AgentView runId={runId} refreshToken={refreshToken} />
        )}
        {tab === "compare" && (
          <CompareView runId={runId} refreshToken={refreshToken} />
        )}
        {tab === "diagnostics" && (
          <DiagnosticsView runId={runId} refreshToken={refreshToken} />
        )}
        {tab === "layout" && (
          <LayoutView runId={runId} refreshToken={refreshToken} />
        )}
      </main>
    </div>
  );
}
