import { expect, test, type Page } from "@playwright/test";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

const RUN = process.env.OSW_E2E_RUN_ID ?? "m2-evidence-001";
const METRICS_PATH = process.env.OSW_E2E_METRICS;

function screenTab(page: Page, name: string) {
  return page
    .getByRole("navigation", { name: "Screens" })
    .getByRole("button", { name, exact: true });
}

function recordMetrics(patch: Record<string, unknown>) {
  if (!METRICS_PATH) return;
  mkdirSync(dirname(METRICS_PATH), { recursive: true });
  let current: Record<string, unknown> = {};
  if (existsSync(METRICS_PATH)) {
    try {
      current = JSON.parse(readFileSync(METRICS_PATH, "utf8")) as Record<string, unknown>;
    } catch {
      current = {};
    }
  }
  writeFileSync(METRICS_PATH, JSON.stringify({ ...current, ...patch }, null, 2));
}

async function executeNextStage(page: Page, nodeId: string) {
  await screenTab(page, "Flow").click();
  await expect(page.locator(`[data-node-id="${nodeId}"]`)).toBeVisible();
  await page.getByRole("button", { name: "执行下一阶段" }).click();
  await expect(page.locator(`[data-node-id="${nodeId}"]`)).toHaveAttribute(
    "data-status",
    "SUCCEEDED",
    { timeout: 15000 },
  );
}

async function approveNextGate(page: Page, gateId: string) {
  await screenTab(page, "Flow").click();
  await page.getByRole("button", { name: "执行下一阶段" }).click();
  await expect(page.getByTestId("submit-review")).toBeVisible();
  await expect(page.locator(`.review-card[data-gate="${gateId}"]`)).toContainText(
    "WAITING_REVIEW",
  );
  await page.getByTestId("review-decision").selectOption("approve");
  await page.getByTestId("submit-review").click();
  await expect(page.locator(`.review-card[data-gate="${gateId}"]`)).toContainText(
    "SUCCEEDED",
  );
}

test("E2E-US1 从零到证据：UI 新建/执行/审批/批注/布局/证据导出", async ({ page }) => {
  test.setTimeout(180_000);
  await page.goto("/");
  await page.getByRole("button", { name: "新建 Run", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "新建 Run" })).toBeVisible();
  await expect(page.getByTestId("input-mapping-preview")).toContainText(
    "S0(generate)",
    { timeout: 5000 },
  );
  await page.getByRole("button", { name: "创建并启动 Run" }).click();
  await expect(page.getByRole("dialog", { name: "新建 Run" })).toBeHidden();
  await expect(page.locator('[data-node-id="S0"]')).toBeVisible({ timeout: 15000 });
  const runId = new URL(page.url()).searchParams.get("run");
  expect(runId).toMatch(/^ui-/);

  await page.getByRole("button", { name: "执行下一阶段" }).click();
  await expect(page.locator('[data-node-id="S0"]')).toHaveAttribute(
    "data-status",
    "SUCCEEDED",
  );

  // G1: open gate via UI and approve
  await page.getByRole("button", { name: "执行下一阶段" }).click();
  await expect(page.getByTestId("submit-review")).toBeVisible();
  await expect(page.locator('.review-card[data-gate="G1"]')).toContainText(
    "WAITING_REVIEW",
  );
  await page.getByTestId("review-decision").selectOption("approve");
  await page.getByTestId("review-comment").fill("G1 spec review approved");
  await page.getByTestId("submit-review").click();
  await expect(page.locator('.review-card[data-gate="G1"]')).toContainText("SUCCEEDED");

  await executeNextStage(page, "S1");

  // G2: request changes with @agent annotation, then respond and approve
  await screenTab(page, "Flow").click();
  await page.getByRole("button", { name: "执行下一阶段" }).click();
  await expect(page.getByTestId("submit-review")).toBeVisible();
  await expect(page.locator('.review-card[data-gate="G2"]')).toContainText(
    "WAITING_REVIEW",
  );
  await page.getByTestId("annotation-artifact-ref").fill("rtl/uart_rx.v");
  await page.getByTestId("annotation-selected-text").fill("overflow counter");
  await page
    .getByTestId("annotation-comment")
    .fill("@agent rx 溢出计数器语义不对，请修正");
  await page.getByTestId("add-annotation").click();
  await expect(page.locator(".pending-list")).toContainText("@agent rx 溢出计数器");
  await page.getByTestId("review-decision").selectOption("request_changes");
  await page.getByTestId("submit-review").click();
  await expect(page.locator('.review-card[data-gate="G2"]')).toContainText(
    "CHANGES_REQUESTED",
  );
  await expect(page.locator(".pair-unanswered")).toContainText("未回应");
  await page.getByTestId("agent-directive-select").selectOption({ index: 1 });
  await page
    .getByTestId("agent-response-text")
    .fill("已修正 rx 溢出计数器并在边界测试中验证");
  await page.getByTestId("add-agent-response").click();
  await page.getByTestId("review-decision").selectOption("approve");
  await page.getByTestId("submit-review").click();
  await expect(page.locator('.review-card[data-gate="G2"]')).toContainText("SUCCEEDED");

  for (const stage of ["S2", "S3", "S4"]) {
    await executeNextStage(page, stage);
  }
  await approveNextGate(page, "G3");
  await executeNextStage(page, "S5");
  await approveNextGate(page, "G4");
  await executeNextStage(page, "S6");
  await approveNextGate(page, "G5");
  for (const stage of [
    "S7",
    "S8",
    "S9",
    "S10",
    "S11",
    "S12",
    "S13",
    "S14",
    "S15",
  ]) {
    await executeNextStage(page, stage);
  }

  await screenTab(page, "Flow").click();
  await expect(page.locator('[data-node-id="S2\'"]')).toHaveAttribute(
    "data-status",
    "SKIPPED",
  );
  await expect(page.locator('[data-node-id="S5b"]')).toHaveAttribute(
    "data-status",
    "SKIPPED",
  );

  await screenTab(page, "Layout").click();
  await expect(page.getByText(/geometry_digest/)).toBeVisible();
  await expect(page.locator(".violation-detail")).toBeVisible();

  await screenTab(page, "Compare").click();
  await expect(page.locator(".compare-panel")).toBeVisible();

  await screenTab(page, "Traceability").click();
  await expect(
    page.getByRole("heading", { name: /Traceability/ }),
  ).toBeVisible();

  await screenTab(page, "Evidence").click();
  await expect(page.locator('[data-badge="self-evidence"]')).toBeVisible();
  await expect(page.locator('[data-badge="reproducibility"]')).toBeVisible();
  await page.getByRole("button", { name: /导出离线证据包/ }).click();
  await expect(page.locator(".export-result")).toContainText("offline_ready: true", {
    timeout: 15000,
  });
  const evidence = await page.evaluate(async (id) => {
    const response = await fetch(`/api/v1/runs/${encodeURIComponent(id ?? "")}/evidence`);
    return response.json();
  }, runId);
  expect(evidence.badges.display).toEqual({ S: "S0", R: "R1" });
  recordMetrics({
    us1_run_id: runId,
    us1_stage_statuses: {
      S0: "SUCCEEDED",
      G1: "SUCCEEDED",
      S1: "SUCCEEDED",
      G2: "SUCCEEDED",
      S15: "SUCCEEDED",
      "S2'": "SKIPPED",
      S5b: "SKIPPED",
    },
    us1_cli_fallback_used: false,
    us1_fixture_boundary: "ui-fixture stages are not LLM/EDA signoff evidence",
  });
});

test("US-1 quality: a11y, keyboard, 200% zoom, first-frame and decision latency", async ({
  page,
  request,
}) => {
  test.setTimeout(180_000);
  const started = Date.now();
  await page.goto(`/?run=${RUN}`);
  await expect(page.locator('[data-node-id="S0"]')).toBeVisible();
  const firstInteractiveMs = Date.now() - started;
  expect(firstInteractiveMs).toBeLessThanOrEqual(3000);

  const audit = await page.evaluate(() => {
    const issues: string[] = [];
    const visible = (element: Element) => {
      const style = window.getComputedStyle(element);
      const rect = element.getBoundingClientRect();
      return (
        style.display !== "none" &&
        style.visibility !== "hidden" &&
        rect.width > 0 &&
        rect.height > 0
      );
    };
    const nameOf = (element: Element) => {
      const html = element as HTMLElement;
      const aria = html.getAttribute("aria-label");
      if (aria && aria.trim()) return aria.trim();
      const labelledby = html.getAttribute("aria-labelledby");
      if (labelledby) {
        const text = labelledby
          .split(/\s+/)
          .map((id) => document.getElementById(id)?.textContent ?? "")
          .join(" ")
          .trim();
        if (text) return text;
      }
      const native = html as HTMLInputElement;
      if (native.labels && native.labels.length > 0) {
        const text = Array.from(native.labels)
          .map((label) => label.textContent ?? "")
          .join(" ")
          .trim();
        if (text) return text;
      }
      const text = html.textContent?.trim();
      if (text) return text;
      return html.getAttribute("title")?.trim() ?? "";
    };
    for (const element of Array.from(
      document.querySelectorAll("button, a, input, select, textarea"),
    )) {
      if (!visible(element)) continue;
      if (element.tagName === "INPUT" && (element as HTMLInputElement).type === "hidden") continue;
      if (!nameOf(element)) {
        issues.push(`missing accessible name: ${element.outerHTML.slice(0, 120)}`);
      }
    }
    for (const image of Array.from(document.querySelectorAll("img"))) {
      if (visible(image) && !image.hasAttribute("alt")) {
        issues.push("img missing alt");
      }
    }
    if (!document.querySelector("main")) issues.push("missing main landmark");
    if (!document.querySelector("nav[aria-label='Screens']")) {
      issues.push("missing screens navigation landmark");
    }
    if (document.querySelectorAll("h1").length !== 1) {
      issues.push("page must have exactly one h1");
    }
    const ids = Array.from(document.querySelectorAll("[id]")).map((item) => item.id);
    const duplicateIds = ids.filter((id, index) => ids.indexOf(id) !== index);
    if (duplicateIds.length > 0) {
      issues.push(`duplicate ids: ${Array.from(new Set(duplicateIds)).join(", ")}`);
    }
    return { issues, checkedAt: new Date().toISOString() };
  });
  expect(audit.issues).toEqual([]);

  // Keyboard path: / and Ctrl+K open command palette; Esc closes; Tab reaches controls with visible focus.
  await page.locator("body").click({ position: { x: 5, y: 5 } });
  await page.keyboard.press("/");
  await expect(page.getByRole("dialog", { name: "Command palette" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Command palette" })).toBeHidden();
  await page.keyboard.press("Control+K");
  await expect(page.getByRole("dialog", { name: "Command palette" })).toBeVisible();
  await page.keyboard.press("Escape");
  const focusTrail: string[] = [];
  await page.getByRole("button", { name: "新建 Run", exact: true }).focus();
  for (let index = 0; index < 5; index += 1) {
    await page.keyboard.press("Tab");
    const info = await page.evaluate(() => {
      const active = document.activeElement as HTMLElement | null;
      const style = active ? window.getComputedStyle(active) : null;
      return {
        tag: active?.tagName ?? "NONE",
        name: active?.getAttribute("aria-label") ?? active?.textContent?.trim().slice(0, 30) ?? "",
        outlineWidth: style?.outlineWidth ?? "0px",
        outlineStyle: style?.outlineStyle ?? "none",
      };
    });
    focusTrail.push(`${info.tag}:${info.name}`);
    expect(info.tag).not.toBe("BODY");
    expect(info.outlineStyle).not.toBe("none");
    expect(info.outlineWidth).not.toBe("0px");
  }
  await screenTab(page, "Evidence").focus();
  await page.keyboard.press("Enter");
  await expect(screenTab(page, "Evidence")).toHaveClass(/active/);

  // 200% zoom: key controls stay present and interactable.
  const zoomCheck = await page.evaluate(() => {
    document.documentElement.style.zoom = "2";
    const control = document.querySelector('[aria-label="Run ID"]') as HTMLElement | null;
    const rect = control?.getBoundingClientRect();
    const result = {
      control_visible: Boolean(control && rect && rect.width > 0 && rect.height > 0),
      body_scroll_width: document.documentElement.scrollWidth,
      viewport_width: window.innerWidth,
    };
    document.documentElement.style.zoom = "";
    return result;
  });
  expect(zoomCheck.control_visible).toBe(true);

  // Decision latency: inject failed S10 on a fresh run, then open Diagnostics and time the cause/next-step.
  const failRunId = `ui-fail-e2e-${Date.now()}`;
  const created = await request.post("/api/v1/runs", {
    data: { run_id: failRunId, requirement: "UART 115200 APB 50MHz" },
  });
  expect(created.ok()).toBeTruthy();
  expect((await request.post(`/api/v1/runs/${failRunId}/start`)).ok()).toBeTruthy();
  const flow = await (await request.get(`/api/v1/runs/${failRunId}/flow`)).json();
  for (const node of flow.nodes as Array<{ id: string; kind: string; status: string }>) {
    if (node.id === "S10") {
      const failed = await request.post(`/api/v1/runs/${failRunId}/stages/S10/execute`, {
        data: { status: "FAILED", error: "fixture injected setup WNS -0.2ns" },
      });
      expect(failed.ok()).toBeTruthy();
      break;
    }
    const current = await (await request.get(`/api/v1/runs/${failRunId}/flow`)).json();
    const thisNode = (current.nodes as Array<{ id: string; kind: string; status: string }>).find(
      (item) => item.id === node.id,
    );
    if (!thisNode || thisNode.status === "SKIPPED") continue;
    if (node.kind === "gate") {
      const opened = await request.post(`/api/v1/runs/${failRunId}/gates/${node.id}/open`);
      expect(opened.ok()).toBeTruthy();
      const binding = (await opened.json()).flow.binding;
      const review = await request.post(`/api/v1/runs/${failRunId}/reviews`, {
        data: { gate: node.id, decision: "approve", ...binding },
      });
      expect(review.ok()).toBeTruthy();
    } else {
      const executed = await request.post(`/api/v1/runs/${failRunId}/stages/${node.id}/execute`, {
        data: {},
      });
      expect(executed.ok()).toBeTruthy();
    }
  }
  const failureStarted = Date.now();
  await page.goto(`/?run=${failRunId}`);
  await screenTab(page, "Diagnostics").click();
  await expect(page.locator(".diagnosis-card")).toBeVisible({ timeout: 15000 });
  await expect(page.locator(".diagnosis-card")).toContainText(/S10/);
  const decisionLatencyMs = Date.now() - failureStarted;
  expect(decisionLatencyMs).toBeLessThanOrEqual(180000);

  recordMetrics({
    axe_core: "not_obtained: offline npm unavailable; dependency not vendored",
    a11y_custom_audit: audit,
    keyboard_focus_trail: focusTrail,
    zoom_200: zoomCheck,
    first_interactive_ms: firstInteractiveMs,
    decision_latency_ms: decisionLatencyMs,
    decision_latency_run_id: failRunId,
    budgets: {
      first_interactive_ms_max: 3000,
      decision_latency_ms_max: 180000,
    },
  });
});

async function flowJson(request: import("@playwright/test").APIRequestContext, runId: string) {
  const response = await request.get(`/api/v1/runs/${runId}/flow`);
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as {
    binding: Record<string, string>;
    nodes: Array<{ id: string; kind: string; status: string; dependencies: string[] }>;
  };
}

async function runToStage(
  request: import("@playwright/test").APIRequestContext,
  runId: string,
  targetId: string,
  targetPayload: Record<string, unknown> = {},
) {
  const initial = await flowJson(request, runId);
  for (const node of initial.nodes) {
    if (node.id === targetId) {
      const executed = await request.post(`/api/v1/runs/${runId}/stages/${targetId}/execute`, {
        data: targetPayload,
      });
      expect(executed.ok(), await executed.text()).toBeTruthy();
      return;
    }
    const current = await flowJson(request, runId);
    const current_node = current.nodes.find((item) => item.id === node.id);
    if (!current_node || current_node.status === "SKIPPED") continue;
    if (node.kind === "gate") {
      const opened = await request.post(`/api/v1/runs/${runId}/gates/${node.id}/open`);
      expect(opened.ok(), await opened.text()).toBeTruthy();
      const binding = (await opened.json()).flow.binding;
      const reviewed = await request.post(`/api/v1/runs/${runId}/reviews`, {
        data: { gate: node.id, decision: "approve", ...binding },
      });
      expect(reviewed.ok(), await reviewed.text()).toBeTruthy();
    } else {
      const executed = await request.post(`/api/v1/runs/${runId}/stages/${node.id}/execute`, {
        data: {},
      });
      expect(executed.ok(), await executed.text()).toBeTruthy();
    }
  }
  throw new Error(`target stage ${targetId} not reached`);
}

test("US-2 导入已有设计：spec+rtl preview 为 validate_degraded/review", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "新建 Run", exact: true }).click();
  await page.getByLabel("需求原文（只读保存）").fill("");
  await page.getByLabel("已有规格（可选）").fill("UART spec");
  await page.getByLabel("已有 RTL（可选）").fill("module uart_top; endmodule");
  await expect(page.getByTestId("input-mapping-preview")).toContainText(
    "S0(validate_degraded) → S1(review)",
    { timeout: 5000 },
  );
  await page.getByRole("button", { name: "创建并启动 Run" }).click();
  await expect(page.locator('[data-node-id="S0"]')).toHaveAttribute(
    "data-mode",
    "validate_degraded",
  );
  await expect(page.locator('[data-node-id="S1"]')).toHaveAttribute("data-mode", "review");
});

test("US-3 validate 模式：需求+规格预览 validate 且标注用户原文只读", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "新建 Run", exact: true }).click();
  await page.getByLabel("已有规格（可选）").fill("UART spec");
  await expect(page.getByTestId("input-mapping-preview")).toContainText("S0(validate)", {
    timeout: 5000,
  });
  await expect(page.getByTestId("readonly-preview")).toContainText("是");
  await page.getByRole("button", { name: "创建并启动 Run" }).click();
  await expect(page.locator('[data-node-id="S0"]')).toHaveAttribute("data-mode", "validate");
});

test("US-4 失败诊断：建议操作二次确认与噪声结论", async ({ page, request }) => {
  const runId = `ui-us4-${Date.now()}`;
  expect(
    (
      await request.post("/api/v1/runs", {
        data: { run_id: runId, requirement: "UART 115200 APB 50MHz" },
      })
    ).ok(),
  ).toBeTruthy();
  expect((await request.post(`/api/v1/runs/${runId}/start`)).ok()).toBeTruthy();
  await runToStage(request, runId, "S10", {
    status: "FAILED",
    error: "fixture injected setup WNS -0.2ns",
  });
  await page.goto(`/?run=${runId}`);
  await screenTab(page, "Diagnostics").click();
  await expect(page.locator(".diagnosis-card")).toBeVisible();
  const actionButton = page.locator(".suggested-action button").first();
  await actionButton.click();
  await expect(page.getByText(/确认执行/)).toBeVisible();
  await page.locator(".confirm-row button", { hasText: "确认" }).click();
  await expect(page.locator(".action-result")).toBeVisible();
});

test("US-5 追踪矩阵断链：无测试需求在 Traceability 屏标出", async ({ page, request }) => {
  const runId = `ui-us5-${Date.now()}`;
  expect(
    (
      await request.post("/api/v1/runs", {
        data: {
          run_id: runId,
          requirement: "UART",
          skip_s0: true,
          skip_s1: true,
          skip_s0_reason: "manual spec",
          skip_s1_reason: "manual rtl",
        },
      })
    ).ok(),
  ).toBeTruthy();
  expect((await request.post(`/api/v1/runs/${runId}/start`)).ok()).toBeTruthy();
  await runToStage(request, runId, "S4", {
    result: {
      requirements: [{ id: "R1", text: "orphan requirement" }],
      tests: [],
      trace_matrix: [],
      trace_edges: [],
    },
  });
  await page.goto(`/?run=${runId}`);
  await screenTab(page, "Traceability").click();
  await expect(page.locator(".trace-panel")).toBeVisible();
  await expect(page.getByText("无测试的需求")).toBeVisible();
  await expect(page.locator(".trace-panel dd", { hasText: "R1" })).toBeVisible();
});

test("US-6 离线证据包：断网打开 index.html 并核对 SHA-256", async ({ page, request, context }) => {
  const runId = `ui-us6-${Date.now()}`;
  expect(
    (
      await request.post("/api/v1/runs", {
        data: { run_id: runId, requirement: "UART 115200 APB 50MHz" },
      })
    ).ok(),
  ).toBeTruthy();
  expect((await request.post(`/api/v1/runs/${runId}/start`)).ok()).toBeTruthy();
  await runToStage(request, runId, "S15");
  const exported = await request.post(`/api/v1/runs/${runId}/evidence/export`);
  expect(exported.ok()).toBeTruthy();
  const payload = await exported.json();
  expect(payload.offline_ready).toBe(true);
  const bundleDir = payload.bundle_dir as string;
  const sums = readFileSync(`${bundleDir}/SHA256SUMS`, "utf8").trim().split("\n");
  const sha = await import("node:crypto");
  const expectedFiles = ["evidence.json", "index.html"];
  for (const line of sums) {
    const [digest, ...rest] = line.trim().split(/\s+/);
    const filename = rest.join(" ").replace(/^\*/, "");
    if (!expectedFiles.includes(filename)) continue;
    const actual = sha
      .createHash("sha256")
      .update(readFileSync(`${bundleDir}/${filename}`))
      .digest("hex");
    expect(actual).toBe(digest);
  }
  await context.setOffline(true);
  await page.goto(`file://${bundleDir}/index.html`);
  await expect(page.getByRole("heading", { name: /OpenSilicon Workstation Evidence/ })).toBeVisible();
  await expect(page.locator("body")).toContainText("S: S0");
  await expect(page.locator("body")).toContainText("R: R1");
  await expect(page.locator("body")).toContainText("Four-part claim cards");
  await context.setOffline(false);
});

test("US-7 日志断线补齐与工具边界拒绝可见", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await screenTab(page, "Logs").click();
  await expect(page.locator(".logs-panel")).toBeVisible();
  await expect(page.locator(".log-entry").first()).toBeVisible();
  const initialCount = await page.locator(".log-entry").count();
  await page.route("**/api/v1/runs/*/logs*", (route) => route.abort());
  await page.getByRole("button", { name: "last_seq 补齐" }).click();
  await expect(page.locator(".panel-error")).toBeVisible();
  await page.unroute("**/api/v1/runs/*/logs*");
  await page.getByRole("button", { name: "last_seq 补齐" }).click();
  await expect(page.locator(".panel-error")).toBeHidden();
  await expect(page.locator(".log-entry")).toHaveCount(initialCount);
  const seqs = await page.locator(".log-entry").evaluateAll((items) =>
    items.map((item) => item.getAttribute("data-seq")),
  );
  expect(new Set(seqs).size).toBe(seqs.length);
  await page.goto("/?run=ui-us7-agent");
  await screenTab(page, "Agent").click();
  await expect(page.locator(".agent-panel")).toBeVisible();
  await expect(page.locator(".data-table")).toContainText("拒绝：TOOL_BOUNDARY_DENIED");
  await expect(page.locator(".data-table")).toContainText("/etc/passwd");
});

test("US-8 噪声内不追逐：Compare 灰色徽标与诊断不构成回归", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await screenTab(page, "Compare").click();
  await expect(page.locator(".compare-panel")).toBeVisible();
  await page.getByPlaceholder("S9").fill("S9");
  await expect(page.locator(".verdict-badge.class-noise").first()).toContainText(
    "within_noise",
  );
  await screenTab(page, "Diagnostics").click();
  await expect(page.locator(".diagnosis-card .noise-conclusion")).toContainText(
    "差异在噪声阈值内，不构成回归",
  );
});
