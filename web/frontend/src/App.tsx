import { useCallback, useEffect, useRef, useState } from "react";
import { executeStage, fetchFlow, openGate } from "./api";
import AgentView from "./AgentView";
import ArtifactsView from "./ArtifactsView";
import CommandPalette, { type CommandItem } from "./CommandPalette";
import CompareView from "./CompareView";
import DiagnosticsView from "./DiagnosticsView";
import EvidenceView from "./EvidenceView";
import FlowView from "./FlowView";
import LayoutView from "./LayoutView";
import LogsView from "./LogsView";
import ReviewView from "./ReviewView";
import RunCreateDialog from "./RunCreateDialog";
import TraceabilityView from "./TraceabilityView";
import type { FlowNode, FlowProjection } from "./types";

type Tab =
  | "flow"
  | "review"
  | "logs"
  | "artifacts"
  | "agent"
  | "compare"
  | "diagnostics"
  | "layout"
  | "traceability"
  | "evidence";

const TABS: Tab[] = [
  "flow",
  "review",
  "logs",
  "artifacts",
  "agent",
  "compare",
  "diagnostics",
  "layout",
  "traceability",
  "evidence",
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
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [selectedNode, setSelectedNode] = useState<FlowNode | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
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
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((value) => !value);
      } else if (event.key === "Escape") {
        setPaletteOpen(false);
      } else if (event.key === "/" && !(event.target instanceof HTMLInputElement)) {
        event.preventDefault();
        setPaletteOpen(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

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

  const executeNode = async (nodeId: string) => {
    setActionBusy(true);
    setActionError(null);
    setActionMessage(null);
    try {
      const result = await executeStage(runId, nodeId);
      setFlow(result.flow);
      setActionMessage(`${nodeId} → ${result.status}（ui-fixture，非 EDA/LLM 签核）`);
      setSelectedNode(null);
      setRefreshToken((value) => value + 1);
    } catch (caught) {
      setActionError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setActionBusy(false);
    }
  };

  const openGateAndReview = async (gateId: string) => {
    setActionBusy(true);
    setActionError(null);
    setActionMessage(null);
    try {
      const result = await openGate(runId, gateId);
      setFlow(result.flow);
      setTab("review");
      setActionMessage(`${gateId} 已进入 WAITING_REVIEW，请在 Review 屏提交审查`);
      setRefreshToken((value) => value + 1);
    } catch (caught) {
      setActionError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setActionBusy(false);
    }
  };

  const advanceNext = async () => {
    if (!flow) return;
    let latest = flow;
    try {
      latest = await fetchFlow(runId);
      setFlow(latest);
    } catch {
      // fall back to the last projected flow; API action will report real errors
    }
    const nodeMap = new Map(latest.nodes.map((node) => [node.id, node]));
    const satisfied = (nodeId: string): boolean => {
      const deps = nodeMap.get(nodeId)?.dependencies ?? [];
      return deps.every((depId) => {
        const dep = nodeMap.get(depId);
        if (!dep) return false;
        if (dep.status === "SKIPPED") return satisfied(depId);
        return dep.status === "SUCCEEDED";
      });
    };
    const next = latest.nodes.find((node) => {
      if (node.status === "SKIPPED" || node.status === "SUCCEEDED") return false;
      if (node.kind === "gate") {
        if (["PENDING", "WAITING_REVIEW", "IN_REVIEW", "CHANGES_REQUESTED"].includes(node.status)) {
          return satisfied(node.id);
        }
        return false;
      }
      return ["PENDING", "STALE"].includes(node.status) && satisfied(node.id);
    });
    if (!next) {
      setActionMessage("当前没有可执行的下一阶段");
      return;
    }
    if (next.kind === "gate") {
      if (next.status === "PENDING") {
        await openGateAndReview(next.id);
      } else {
        setTab("review");
        setActionMessage(`${next.id} 正在等待审查`);
      }
      return;
    }
    await executeNode(next.id);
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
  const paletteItems: CommandItem[] = [
    ...TABS.map((item) => ({
      id: `tab-${item}`,
      label: `打开 ${item[0].toUpperCase() + item.slice(1)} 屏`,
      hint: "切换屏幕",
      action: () => setTab(item),
    })),
    {
      id: "refresh",
      label: "刷新当前 Run",
      hint: "重新拉取投影",
      action: () => setRefreshToken((value) => value + 1),
    },
    {
      id: "notifications",
      label: "打开通知抽屉",
      hint: "查看通知队列",
      action: () => setNotifyOpen(true),
    },
    {
      id: "help",
      label: "快捷键帮助",
      hint: "⌘K / Ctrl+K 打开命令面板，Esc 关闭，/ 聚焦搜索",
      action: () => setNotifyOpen(true),
    },
  ];

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>OpenSilicon Workstation</h1>
          <p>
            M3 screens: Flow · Review · Logs · Layout · Compare · Diagnostics ·
            Traceability · Evidence · Agent（9 核心屏 + 抽屉 + ⌘K）
          </p>
        </div>
        <div className="run-controls">
          <button type="button" onClick={() => setCreateOpen(true)}>
            新建 Run
          </button>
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
            aria-keyshortcuts="Control+K Meta+K"
            onClick={() => setPaletteOpen(true)}
          >
            ⌘K 命令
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
        <aside className="notification-panel drawer" role="dialog" aria-label="通知抽屉">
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
          <FlowView
            flow={flow}
            loading={loading}
            error={error}
            onSelectNode={(node) => setSelectedNode(node)}
            onAdvance={() => void advanceNext()}
            actionBusy={actionBusy}
            actionError={actionError}
          />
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
        {tab === "traceability" && (
          <TraceabilityView runId={runId} refreshToken={refreshToken} />
        )}
        {tab === "evidence" && (
          <EvidenceView runId={runId} refreshToken={refreshToken} />
        )}
      </main>
      {selectedNode && (
        <aside className="drawer stage-drawer" role="dialog" aria-label="Stage detail drawer">
          <button type="button" onClick={() => setSelectedNode(null)}>
            关闭
          </button>
          <h3>{selectedNode.id} · {selectedNode.title}</h3>
          <dl>
            <dt>状态</dt><dd>{selectedNode.status}</dd>
            <dt>尝试</dt><dd>{selectedNode.attempt}</dd>
            <dt>分组</dt><dd>{selectedNode.group}</dd>
            <dt>类型</dt><dd>{selectedNode.display_kind}</dd>
            <dt>STALE 原因</dt><dd>{selectedNode.stale_reason ?? "—"}</dd>
            <dt>批准</dt><dd>{JSON.stringify(selectedNode.approval)}</dd>
          </dl>
          {selectedNode.kind === "stage" &&
            ["PENDING", "STALE"].includes(selectedNode.status) && (
              <button type="button" disabled={actionBusy} onClick={() => void executeNode(selectedNode.id)}>
                执行此阶段
              </button>
            )}
          {selectedNode.kind === "gate" && selectedNode.status === "PENDING" && (
            <button type="button" disabled={actionBusy} onClick={() => void openGateAndReview(selectedNode.id)}>
              打开此闸门
            </button>
          )}
        </aside>
      )}
      {(actionError || actionMessage) && (
        <p
          className={actionError ? "panel-error" : "action-message"}
          role={actionError ? "alert" : "status"}
          data-testid="action-status"
        >
          {actionError ?? actionMessage}
        </p>
      )}
      <RunCreateDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(newRunId) => {
          setRunId(newRunId);
          setDraftRunId(newRunId);
          window.history.replaceState(null, "", `?run=${encodeURIComponent(newRunId)}`);
          setTab("flow");
          setSelectedNode(null);
          setActionError(null);
          setActionMessage(`Run ${newRunId} 已创建并启动`);
          setRefreshToken((value) => value + 1);
        }}
      />
      <CommandPalette open={paletteOpen} items={paletteItems} onClose={() => setPaletteOpen(false)} />
    </div>
  );
}
