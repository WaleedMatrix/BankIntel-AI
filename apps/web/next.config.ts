import type { NextConfig } from "next";

const port = process.env.BANKINTEL_LIVE_API_PORT;
const publicDemo = process.env.BANKINTEL_PUBLIC_DEMO === "1";
if ((process.env.VERCEL === "1" || process.env.VERCEL_ENV) && !publicDemo) {
  throw new Error("Vercel builds require BANKINTEL_PUBLIC_DEMO=1");
}
if (publicDemo && port) {
  throw new Error("The public demo cannot configure a live API");
}
if (port && (!/^\d{1,5}$/.test(port) || Number(port) < 1 || Number(port) > 65535)) {
  throw new Error("Invalid local BankIntel API port");
}

const config: NextConfig = publicDemo ? {
  output: "export",
  trailingSlash: true,
  env: { NEXT_PUBLIC_BANKINTEL_STATIC_NAVIGATION: "1" },
} : {
  env: { NEXT_PUBLIC_BANKINTEL_STATIC_NAVIGATION: "0" },
  async rewrites() {
    return port ? [{
      source: "/api/v1/live/:endpoint*",
      destination: `http://127.0.0.1:${port}/api/v1/live/:endpoint*`,
    }] : [];
  },
};

export default config;
