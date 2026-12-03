import { defineConfig } from "@playwright/test";

const port = 3417;
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "./tests",
  timeout: 45_000,
  expect: { timeout: 12_000 },
  workers: 2,
  use: {
    baseURL,
    channel: process.env.BANKINTEL_BROWSER || undefined,
    reducedMotion: "reduce",
    viewport: { width: 1440, height: 1000 },
    trace: "retain-on-failure",
  },
  webServer: {
    command: `npm run start -- --hostname 127.0.0.1 --port ${port}`,
    url: baseURL,
    timeout: 30_000,
  },
});
