import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://127.0.0.1:3000",
    headless: true,
    ignoreHTTPSErrors: process.env.E2E_SELF_SIGNED_TLS === "1",
    channel: "chrome",
    viewport: { width: 1440, height: 1060 },
    trace: "retain-on-failure",
  },
  reporter: "list",
});
