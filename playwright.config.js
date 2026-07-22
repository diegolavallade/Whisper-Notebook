import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/e2e",
  globalSetup: "./tests/e2e/global-setup.js",
  timeout: 30_000,
  fullyParallel: false,
  use: {
    baseURL: "http://127.0.0.1:8765",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "desktop", use: { browserName: "chromium", channel: "msedge", viewport: { width: 1440, height: 920 } } },
    { name: "mobile", use: { browserName: "chromium", channel: "msedge", viewport: { width: 390, height: 844 }, isMobile: true } },
  ],
});
