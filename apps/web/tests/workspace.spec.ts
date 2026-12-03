import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const screens = [
  ["/", "Intelligence overview"],
  ["/copilot", "AI Copilot"],
  ["/documents", "Document intelligence"],
  ["/compliance", "Compliance intelligence"],
  ["/financial-risk", "Financial risk intelligence"],
  ["/agents", "Agent operations"],
] as const;

test("start a recorded analysis and open its authoritative evidence", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Start Analysis" }).click();
  const question = page.getByRole("textbox", { name: "Your question" });
  await expect(question).toBeFocused();
  await page.getByRole("button", { name: "Use example" }).click();
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Verified recorded claim")).toBeVisible();
  const source = page.getByRole("button", { name: "Source · Page 1" });
  await source.click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText("The Cedar reserve floor is 2.50%.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(source).toBeFocused();
  await question.fill("Approve a loan");
  await question.press("Control+Enter");
  await expect(page.getByText("Abstained", { exact: true })).toBeVisible();
});

test("filter the catalog and withhold the inventory source preview", async ({ page }) => {
  await page.goto("/documents");
  await page.getByRole("combobox", { name: "Eligibility" }).selectOption("withheld");
  await page.getByRole("button", { name: "Prudential Regulations for SME Financing", exact: true }).click();
  await expect(page.getByRole("dialog").getByText("Evidence preview unavailable")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("textbox", { name: "Search documents" }).fill("no matches expected");
  await expect(page.getByText("No matching sources")).toBeVisible();
  await page.getByRole("button", { name: "Reset filters" }).click();
  await expect(page.getByRole("button", { name: "Cedar reserve floor" })).toBeVisible();
});

test("select records, inspect calculation operands and open reports", async ({ page }) => {
  const duplicateKeys: string[] = [];
  page.on("console", (entry) => {
    if (entry.text().includes("two children with the same key")) duplicateKeys.push(entry.text());
  });
  await page.goto("/financial-risk");
  const customer = page.getByRole("combobox", { name: "Fictional customer" });
  const profitability = page.getByLabel("Financial risk indicators").getByRole("row", { name: /Profitability/i });
  await expect(customer).toHaveValue("customer-01");
  await expect(profitability).toHaveCount(4);
  await expect(profitability.getByRole("cell", { name: "< 5%", exact: true })).toHaveCount(2);
  await page.getByRole("button", { name: /Current ratio/ }).click();
  await expect(page.getByRole("dialog").getByText("Attributed statement inputs")).toBeVisible();
  await page.keyboard.press("Escape");
  await customer.selectOption("customer-02");
  await expect(profitability).toHaveCount(4);
  await expect(profitability.getByRole("cell", { name: "< 5%", exact: true })).toHaveCount(2);
  expect(duplicateKeys).toEqual([]);
  await page.getByText("View exact chart values").click();
  await expect(page.getByLabel("Exact chart values").getByRole("table")).toBeVisible();
  await page.goto("/compliance");
  await page.getByRole("combobox", { name: "Synthetic comparison scenario" }).selectOption("compliance-03");
  await expect(page.getByText("Policy evidence unavailable")).toBeVisible();
  await page.getByRole("button", { name: "View analytical report" }).click();
  await expect(page.getByRole("dialog").getByText("Report fingerprint")).toBeVisible();
});

test("navigate by command palette and replay, approve, reset and reject a draft", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Control+k");
  const search = page.getByRole("textbox", { name: "Search workspace records" });
  await search.fill("Integrated banking analysis");
  await search.press("Enter");
  await expect(page.getByRole("heading", { name: "Agent operations" })).toBeVisible();
  await page.getByRole("button", { name: "Play recording" }).click();
  await expect(page.getByText("Replaying recorded events…")).toBeVisible();
  await page.getByRole("button", { name: "Show full trace" }).click();
  await page.getByText("answer_banking_question", { exact: true }).click();
  await expect(page.locator("details[open]").getByText("Execution ID", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open human review" }).click();
  const review = page.getByRole("dialog");
  await review.getByRole("button", { name: "Approve demo draft" }).click();
  await expect(review.getByRole("status")).toContainText("Demo decision approved");
  await review.getByRole("button", { name: "Reset demo decision" }).click();
  await review.getByRole("button", { name: "Reject demo draft" }).click();
  await expect(review.getByRole("status")).toContainText("Demo decision rejected");
});

for (const [path, title] of screens) {
  test(`accessibility and layout of ${title}`, async ({ page }) => {
    const errors: string[] = [];
    const requests: string[] = [];
    page.on("request", (request) => {
      if (new URL(request.url()).origin !== new URL(page.url()).origin) requests.push(request.url());
    });
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (entry) => { if (entry.type() === "error") errors.push(entry.text()); });
    await page.goto(path);
    await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible();
    for (const width of [1920, 1440, 1280, 1024, 768, 412, 320]) {
      await page.setViewportSize({ width, height: 940 });
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth), { message: `No page overflow at ${width}px` }).toBeLessThanOrEqual(0);
    }
    await page.setViewportSize({ width: 1440, height: 940 });
    for (const mode of ["dark", "light"]) {
      const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
      expect(result.violations, `Accessibility before switching to ${mode}`).toEqual([]);
      await page.getByRole("button", { name: `Switch to ${mode} theme` }).click();
    }
    expect(errors).toEqual([]);
    expect(requests.filter((url) => !url.startsWith(new URL(page.url()).origin))).toEqual([]);
  });
}

test("mobile navigation and persistent theme", async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 900 });
  await page.goto("/");
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("dialog").getByRole("link", { name: "Documents" }).click();
  await expect(page.getByRole("heading", { name: "Document intelligence" })).toBeVisible();
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await page.reload();
  await expect(page.getByRole("button", { name: "Switch to light theme" })).toBeVisible();
});

test("recorded host keeps the live API unavailable", async ({ page }) => {
  for (const path of ["/api/v1/live/workspace", "/api/v1/live/session", "/api/v1/live/workflows"]) {
    expect((await page.request.get(path)).status()).toBe(404);
  }
  // Production static hosts normally answer missing POST paths with 404 or 405.
  // The local static file server answers unsupported methods with 501.
  for (const path of ["/api/v1/live/session", "/api/v1/live/workflows", "/api/v1/live/workflows/test/review"]) {
    const response = await page.request.post(path, { data: {} });
    expect([404, 405, 501]).toContain(response.status());
  }
  await page.goto("/");
  await expect(page.getByText("Recorded demo", { exact: true })).toBeVisible();
  await expect(page).toHaveTitle("BankIntel AI");
  const image = await page.locator('meta[property="og:image"]').getAttribute("content");
  expect(image).toBeTruthy();
  const preview = await page.request.get(new URL(image!, page.url()).pathname);
  expect(preview.ok()).toBe(true);
  expect(preview.headers()["content-type"]).toContain("image/png");
  const icon = await page.locator('link[rel="icon"]').first().getAttribute("href");
  expect(icon).toBeTruthy();
  expect((await page.request.get(new URL(icon!, page.url()).pathname)).ok()).toBe(true);
  await page.goto("/financial-risk");
  await expect(page).toHaveTitle("Financial Risk | BankIntel AI");
});
