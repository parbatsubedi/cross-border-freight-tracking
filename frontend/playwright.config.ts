import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests against the running stack (docker compose up -d; seed data loaded).
 * They create uniquely named records through the API and never modify the demo accounts.
 * Uses the locally installed Google Chrome (no browser download): set E2E_CHANNEL to change it.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1, // one dev server and one shared database
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    channel: process.env.E2E_CHANNEL ?? "chrome",
    headless: true,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    locale: "en-GB",
    timezoneId: "Asia/Kathmandu",
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1400, height: 900 } }, testIgnore: /driver\.spec/ },
    { name: "phone", use: { ...devices["Pixel 7"], channel: process.env.E2E_CHANNEL ?? "chrome" }, testMatch: /driver\.spec/ },
  ],
});
