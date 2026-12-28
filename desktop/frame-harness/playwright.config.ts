// Playwright config for the window-frame harness (tsk-ujycpe). Drives the real
// Window component over a wallpaper in Chromium. The harness dev server is
// started separately from desktop/ with:
//   npx vite --config frame-harness/vite.config.ts --port 5199
// then the specs run with:
//   npx playwright test --config frame-harness/playwright.config.ts
// Set FRAME_HARNESS_URL to point the specs at a different server, and
// FRAME_CHROMIUM to use another Chromium than Playwright's own. This config is deliberately OUTSIDE the app's
// tests/ directory so the CI desktop-e2e job (webkit, real backend) does not
// pick the harness spec up.
import { defineConfig, devices } from "@playwright/test";

const CHROMIUM = process.env.FRAME_CHROMIUM;

export default defineConfig({
  testDir: "./tests",
  testMatch: "window-*.spec.ts",
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://localhost:5199",
    viewport: { width: 1440, height: 900 },
    launchOptions: {
      ...(CHROMIUM ? { executablePath: CHROMIUM } : {}),
      args: ["--no-sandbox", "--disable-gpu"],
    },
    ...devices["Desktop Chrome"],
  },
});