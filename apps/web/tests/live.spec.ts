import { mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { expect, test, type BrowserContext } from "@playwright/test";
import type { LiveRun } from "../lib/live";

test("authenticated analysis, citations, MCP activity and exact human review", async ({ page, browser }) => {
  const origin = "http://127.0.0.1:3417";
  const destination = process.env.BANKINTEL_LIVE_SCREENSHOTS;
  if (destination) await mkdir(destination, { recursive: true });
  const signIn = async (context: BrowserContext, username: "analyst" | "reviewer") => {
    const passphrase = process.env[`BANKINTEL_LIVE_${username.toUpperCase()}_SECRET`];
    if (!passphrase) throw new Error("Local credentials are required for the live integration run");
    const response = await context.request.post(`${origin}/api/v1/live/session`, {
      headers: { Origin: origin }, data: { username, passphrase },
    });
    expect(response.status()).toBe(200);
  };
  await page.goto("/copilot");
  const passphrase = process.env.BANKINTEL_LIVE_ANALYST_SECRET;
  if (!passphrase) throw new Error("Local analyst credential is required");
  await page.getByLabel("Passphrase").fill(passphrase);
  await page.getByLabel("Passphrase").press("Enter");
  await expect(page.getByRole("heading", { name: "AI Copilot" })).toBeVisible();
  await page.getByRole("button", { name: "Use example" }).click();
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Verified live claim")).toBeVisible({ timeout: 80_000 });
  const grounded = await (await page.request.get(`${origin}/api/v1/live/workspace`)).json() as { workflows: LiveRun[] };
  expect(grounded.workflows).toHaveLength(1);
  await expect(page.getByText("The Cedar reserve floor is 2.50%.")).toBeVisible();
  await page.getByRole("button", { name: "Source · Page 1" }).click();
  await expect(page.getByRole("dialog").getByText("The Cedar reserve floor is 2.50%.")).toBeVisible();
  if (destination) await page.screenshot({ path: resolve(destination, "01-live-copilot.png") });
  await page.keyboard.press("Escape");
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Intelligence overview" })).toBeVisible();
  await expect(page.getByText("Live workflows", { exact: true })).toBeVisible();
  await page.goto("/documents");
  await expect(page.getByRole("heading", { name: "Document intelligence" })).toBeVisible();
  await expect(page.getByRole("button", { name: /cedar-reserve-policy/i })).toBeVisible();
  await expect(page.getByText("sentinel", { exact: false })).toHaveCount(0);
  await page.goto("/financial-risk");
  await page.getByRole("button", { name: /Current ratio/ }).click();
  await expect(page.getByRole("dialog").getByText("Attributed statement inputs")).toBeVisible();
  if (destination) await page.screenshot({ path: resolve(destination, "02-live-financial.png") });
  await page.goto("/compliance");
  await expect(page.getByRole("heading", { name: "Field comparison" })).toBeVisible();
  await page.getByRole("button", { name: "View analytical report" }).click();
  await expect(page.getByRole("dialog").getByText("Report fingerprint")).toBeVisible();
  if (destination) await page.screenshot({ path: resolve(destination, "03-live-compliance.png") });
  await page.goto("/agents");
  await page.getByRole("button", { name: "Run workflow" }).click();
  await expect(page.getByText("calculate_financial_ratios", { exact: true })).toBeVisible({ timeout: 100_000 });
  await expect(page.getByText("answer_banking_question", { exact: true })).toBeVisible();
  if (destination) await page.screenshot({ path: resolve(destination, "04-live-execution.png"), fullPage: true });
  await expect(page.getByRole("button", { name: "Open human review" })).toBeVisible({ timeout: 30_000 });
  const run = page.url();
  const runId = new URL(run).searchParams.get("item");
  expect(runId).toBeTruthy();
  const integrated = await (await page.request.get(`${origin}/api/v1/live/workflows/${runId}`)).json() as LiveRun;
  expect(integrated.calls).toBe(9);
  console.log(JSON.stringify({
    grounded_elapsed_ms: grounded.workflows[0].elapsed,
    integrated_elapsed_ms: integrated.elapsed,
    generation_tool_ms: [...grounded.workflows[0].steps, ...integrated.steps]
      .filter((event) => event.tool === "answer_banking_question").map((event) => event.duration),
  }));
  await page.getByRole("button", { name: "Open human review" }).click();
  await expect(page.getByRole("button", { name: "Approve draft" })).toHaveCount(0);
  const reviewer = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  try {
    await signIn(reviewer, "reviewer");
    const reviewerPage = await reviewer.newPage();
    await reviewerPage.goto(run);
    await reviewerPage.getByRole("button", { name: "Open human review" }).click();
    if (destination) await reviewerPage.screenshot({ path: resolve(destination, "05-live-checkpoint.png") });
    await reviewerPage.getByRole("button", { name: "Approve draft" }).click();
    await expect(reviewerPage.getByRole("dialog").getByText("Approved by reviewer")).toBeVisible();
    if (destination) await reviewerPage.screenshot({ path: resolve(destination, "06-live-reviewed.png") });
    await reviewerPage.keyboard.press("Escape");
    await reviewerPage.getByRole("combobox", { name: "Workflow type" }).selectOption("compliance");
    await reviewerPage.getByRole("button", { name: "Run workflow" }).click();
    await expect(reviewerPage.getByRole("button", { name: "Open human review" })).toBeVisible({ timeout: 45_000 });
    await reviewerPage.getByRole("button", { name: "Open human review" }).click();
    await reviewerPage.getByRole("textbox", { name: "Review reason (required for rejection)" }).fill("Synthetic validation decision.");
    await reviewerPage.getByRole("button", { name: "Reject draft" }).click();
    await expect(reviewerPage.getByRole("dialog").getByText("Rejected by reviewer")).toBeVisible();
  } finally {
    await reviewer.close();
  }
});
