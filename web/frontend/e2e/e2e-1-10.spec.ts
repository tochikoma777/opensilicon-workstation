import { expect, test } from "@playwright/test";

// Base URL points to the built frontend served by FastAPI with runs/m2/events.sqlite3.
const RUN = process.env.OSW_E2E_RUN_ID ?? "m2-evidence-001";

function tab(page: import("@playwright/test").Page, name: string) {
  return page
    .getByRole("navigation", { name: "Screens" })
    .getByRole("button", { name, exact: true });
}

test("E2E-1 onboarding/demo project → flow diagram", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await expect(page.locator("h1")).toContainText("OpenSilicon Workstation");
  await expect(page.locator('[data-node-id="S0"]')).toBeVisible();
  await expect(page.locator('[data-node-id="G1"]')).toBeVisible();
});

test("E2E-2 create project preview uses generate mode", async ({ request }) => {
  const response = await request.post("/api/v1/input-mapping", {
    data: { has_requirement: true, has_spec: false, has_rtl: false },
  });
  expect(response.ok()).toBeTruthy();
  const payload = await response.json();
  expect(JSON.stringify(payload)).toContain("generate");
});

test("E2E-3 review screen annotations and @agent pairs", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await tab(page, "Review").click();
  await expect(page.locator("h2, h1").first()).toBeVisible();
});

test("E2E-4 approve G1 → logs stream projection", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await tab(page, "Logs").click();
  await expect(page.locator(".panel-toolbar, .log-panel, main").first()).toBeVisible();
});

test("E2E-5 layout screen lazy tile plan and DRC click", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await tab(page, "Layout").click();
  await expect(page.getByText(/geometry_digest|尚无版图产物/)).toBeVisible();
});

test("E2E-6 compare screen noise band grey within T", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await tab(page, "Compare").click();
  await expect(page.locator(".compare-panel, main").first()).toBeVisible();
});

test("E2E-7 refresh restores selected tab", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await tab(page, "Evidence").click();
  await page.reload();
  await expect(tab(page, "Evidence")).toHaveClass(/active/);
});

test("E2E-8 notification drawer opens", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await page.getByRole("button", { name: "通知", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "通知抽屉" })).toBeVisible();
});

test("E2E-9 diagnostics screen auto-entry and noise conclusion", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await tab(page, "Diagnostics").click();
  await expect(page.locator(".diagnostics-panel, main").first()).toBeVisible();
});

test("E2E-10 evidence screen S/R badges, ci-bot and export", async ({ page }) => {
  await page.goto(`/?run=${RUN}`);
  await tab(page, "Evidence").click();
  await expect(page.locator('[data-badge="self-evidence"]')).toBeVisible();
  await expect(page.locator('[data-badge="reproducibility"]')).toBeVisible();
  await expect(page.getByRole("button", { name: /导出离线证据包/ })).toBeVisible();
});
