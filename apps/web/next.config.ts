import type { NextConfig } from "next";

const port = process.env.BANKINTEL_LIVE_API_PORT;
if (port && (!/^\d{1,5}$/.test(port) || Number(port) < 1 || Number(port) > 65535)) {
  throw new Error("Invalid local BankIntel API port");
}

const config: NextConfig = {
  async rewrites() {
    return port ? [{
      source: "/api/v1/live/:endpoint*",
      destination: `http://127.0.0.1:${port}/api/v1/live/:endpoint*`,
    }] : [];
  },
};

export default config;
