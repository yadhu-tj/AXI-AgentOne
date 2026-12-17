import { defineConfig } from "@playwright/test";

const baseURL = new URL(process.env.AXI_DEMO_TEST_ORIGIN || "http://localhost:3000");
if (!["localhost", "127.0.0.1", "[::1]"].includes(baseURL.hostname)) {
  throw new Error("Run the demo check against a disposable local AXI workspace.");
}

export default defineConfig({
  testDir: "./tests",
  testMatch: "**/demo.integration.js",
  use: {
    baseURL: baseURL.origin,
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {},
  },
});
