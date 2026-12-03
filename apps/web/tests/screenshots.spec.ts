import { mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

const destination = process.env.BANKINTEL_SCREENSHOTS;

test("capture the implemented product views", async ({ page }) => {
  test.skip(!destination, "Set BANKINTEL_SCREENSHOTS to capture the workstation");
  const target = resolve(destination!);
  await mkdir(target, { recursive: true });
  async function shot(name: string) {
    await page.evaluate(() => document.fonts.ready);
    if (["01-overview", "05-financial-risk", "08-dark-theme", "09-mobile"].includes(name)) {
      await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
    }
    await page.screenshot({ path: resolve(target, `${name}.png`), animations: "disabled" });
  }
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Intelligence overview" })).toBeVisible();
  await shot("01-overview");
  await page.getByRole("link", { name: "Start Analysis" }).click();
  await page.getByRole("button", { name: "Use example" }).click();
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Verified recorded claim")).toBeVisible();
  await shot("02-copilot");
  const routes = [
    ["/documents", "Document intelligence", "03-documents"],
    ["/compliance", "Compliance intelligence", "04-compliance"],
    ["/financial-risk", "Financial risk intelligence", "05-financial-risk"],
    ["/agents", "Agent operations", "06-agents"],
  ];
  for (const [path, heading, filename] of routes) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
    await shot(filename);
  }
  await page.getByRole("button", { name: "Open human review" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await shot("07-human-review");
  await page.keyboard.press("Escape");
  await page.goto("/");
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await shot("08-dark-theme");
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await page.setViewportSize({ width: 412, height: 900 });
  await page.goto("/financial-risk");
  await expect(page.getByRole("heading", { name: "Financial risk intelligence" })).toBeVisible();
  await shot("09-mobile");
});
