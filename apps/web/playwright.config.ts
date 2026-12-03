import { resolve } from "node:path";
import { defineConfig } from "@playwright/test";

const port = 3417;
const deployed = process.env.BANKINTEL_DEPLOYED_DEMO_URL;
if (deployed && new URL(deployed).protocol !== "https:") {
  throw new Error("Use the verified HTTPS address for a deployed demo");
}
const baseURL = deployed || `http://127.0.0.1:${port}`;
const live = Boolean(process.env.BANKINTEL_TEST_LIVE);
const publicDemo = process.env.BANKINTEL_PUBLIC_DEMO === "1";
if (deployed && live) throw new Error("Deployed verification is recorded-only");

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
  webServer: deployed ? undefined : {
    command: publicDemo
      ? `python -c "from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer; ThreadingHTTPServer.request_queue_size = 128; ThreadingHTTPServer(('127.0.0.1', ${port}), SimpleHTTPRequestHandler).serve_forever()"`
      : `npm run start -- --hostname 127.0.0.1 --port ${port}`,
    cwd: publicDemo ? resolve("out") : undefined,
    url: baseURL,
    timeout: 30_000,
    stderr: publicDemo ? "ignore" : "pipe",
    env: { BANKINTEL_LIVE_ANALYST_SECRET: "", BANKINTEL_LIVE_REVIEWER_SECRET: "" },
  },
});
