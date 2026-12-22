import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
const handbook = path.resolve(here, "../../sample-docs/员工手册-节选.md");

test("demo mode: create KB, upload, stream cited answer, persist on reload, clean up", async ({
  page,
}) => {
  const kbName = `E2E 知识库 ${Date.now()}`;
  await page.goto("/", { waitUntil: "networkidle" });
  await expect(page.locator(".app-shell")).toBeVisible();

  // Create an isolated knowledge base through the UI.
  await page.locator(".kb-switch-btn").click();
  await page.getByRole("button", { name: "新建知识库" }).click();
  const createDialog = page.getByRole("dialog");
  await expect(createDialog).toBeVisible();
  await createDialog.locator("input").fill(kbName);
  await createDialog.locator("textarea").fill("Playwright 端到端测试 · 自动清理");
  await createDialog.locator('button[type="submit"]').click();
  await expect(createDialog).toBeHidden();
  await expect(page.locator(".kb-switch-name")).toHaveText(kbName);

  // Upload a real markdown document and wait for the background ingestion job.
  await page.locator(".docs-nav-btn").click();
  await expect(page.locator(".docs-view")).toBeVisible();
  await page.locator('input[type="file"]').setInputFiles(handbook);
  const readyCard = page.locator(".doc-card").filter({ hasText: "员工手册" });
  await expect(readyCard).toBeVisible({ timeout: 20_000 });
  await expect(readyCard.locator(".status-ready")).toHaveText(/可检索/, {
    timeout: 20_000,
  });
  await expect(readyCard).toContainText("重建索引");

  // Ask a question: the browser reads SSE from a fetch POST request.
  await page.locator(".new-chat-btn").click();
  await expect(page.locator(".chat-hero")).toBeVisible();
  await page.locator('textarea[aria-label="输入你的问题"]').fill("员工每年有几天带薪年假？可以结转吗？");
  await page.locator(".send-btn").click();
  await expect(page.locator(".stop-btn")).toBeVisible();
  const assistant = page.locator(".message-assistant").last();
  await expect(assistant.locator(".answer-actions")).toBeVisible({ timeout: 30_000 });
  await expect(assistant.locator(".answer-content")).toContainText(/10\s*天/);
  await expect(assistant.locator(".cite-ref").first()).toBeVisible();
  await expect(assistant.locator(".sources-toggle")).toContainText("引用来源");

  // Inline citation opens the matching source card with document + locator + quote.
  await assistant.locator(".cite-ref").first().click();
  const sourceCard = assistant.locator(".source-card.is-highlighted");
  await expect(sourceCard).toBeVisible();
  await expect(sourceCard).toContainText("员工手册");
  await expect(sourceCard).toContainText("年假");
  await expect(sourceCard.locator(".source-quote")).toContainText("带薪年假");

  // A reload restores the active KB, conversation, answer, citations and trace from the DB.
  await page.reload({ waitUntil: "networkidle" });
  await expect(page.locator(".kb-switch-name")).toHaveText(kbName);
  const restored = page.locator(".message-assistant").last();
  await expect(restored.locator(".answer-actions")).toBeVisible({ timeout: 20_000 });
  await expect(restored.locator(".answer-content")).toContainText(/10\s*天/);
  await expect(restored.locator(".cite-ref").first()).toBeVisible();
  await restored.locator(".trace-details summary").click();
  await expect(restored.locator(".trace-details")).toContainText("向量检索");

  // Clean up through the KB settings dialog (also exercises the delete flow).
  await page.locator(".docs-nav-btn").click();
  await expect(page.locator(".docs-view")).toBeVisible();
  await page.locator(".docs-head .btn-ghost").click();
  const settingsDialog = page.getByRole("dialog");
  await expect(settingsDialog).toBeVisible();
  await settingsDialog.locator(".btn-danger-outline").click();
  await settingsDialog.locator(".danger-confirm .btn-danger").click();
  await expect(settingsDialog).toBeHidden({ timeout: 10_000 });
  await expect(page.locator(".kb-switch-name")).not.toHaveText(kbName);
});

test("mobile: navigation drawer opens and closes", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/", { waitUntil: "networkidle" });
  await expect(page.locator(".app-shell")).toBeVisible();
  const sidebar = page.locator(".sidebar");
  const closedBox = await sidebar.boundingBox();
  expect(closedBox?.x ?? 0).toBeLessThan(0);

  await page.locator(".mobile-menu-btn").click();
  await expect(page.locator(".app-shell")).toHaveClass(/sidebar-open/);
  await page.waitForTimeout(400);
  const openBox = await sidebar.boundingBox();
  expect(openBox?.x ?? -1).toBeGreaterThanOrEqual(0);
  await expect(sidebar.getByRole("button", { name: "新对话" })).toBeVisible();

  await page.locator(".sidebar-close").click();
  await expect(page.locator(".app-shell")).not.toHaveClass(/sidebar-open/);
});
