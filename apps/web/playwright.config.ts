import { defineConfig } from "@playwright/test";

const port = 3417;
const baseURL = `http://127.0.0.1:${port}`;
const live = Boolean(process.env.BANKINTEL_TEST_LIVE);

export default defineConfig({
  testDir: "./tests",
  testMatch: live ? "**/live.spec.ts" : ["**/workspace.spec.ts", "**/screenshots.spec.ts"],
  timeout: live ? 180_000 : 45_000,
  expect: { timeout: 12_000 },
  workers: 2,
  use: {
    baseURL,
    channel: process.env.BANKINTEL_BROWSER || undefined,
    reducedMotion: "reduce",
    viewport: { width: 1440, height: 1000 },
    trace: live ? "off" : "retain-on-failure",
  },
  webServer: {
    command: `npm run start -- --hostname 127.0.0.1 --port ${port}`,
    url: baseURL,
    timeout: 30_000,
    env: { BANKINTEL_LIVE_ANALYST_SECRET: "", BANKINTEL_LIVE_REVIEWER_SECRET: "" },
  },
});
