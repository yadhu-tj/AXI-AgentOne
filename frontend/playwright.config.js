import { defineConfig } from "@playwright/test";

const port = Number(process.env.AXI_BROWSER_TEST_PORT || 3000);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error("Choose a valid local browser test port.");
const baseURL = `http://localhost:${port}`;

export default defineConfig({
  testDir: "./tests",
  use: {
    baseURL,
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {},
  },
  webServer: {
    command: `node node_modules/vite/bin/vite.js --bypass-lock --host localhost --port ${port} --strictPort`,
    url: baseURL,
    reuseExistingServer: !process.env.CI,
  },
});
