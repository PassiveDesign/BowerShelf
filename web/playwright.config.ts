import { defineConfig } from "@playwright/test";

// Run by scripts/ci/e2e.sh, which starts the servers and sets the addresses.
export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  retries: 0,
  forbidOnly: true,
  globalTimeout: 40 * 60 * 1000,
  globalSetup: "./e2e/global-setup.ts",
  reporter: [["list"]],
  // Routed requests are not seen once a worker handles them. offline.spec.ts allows it.
  use: {
    baseURL: process.env.E2E_MAIN_URL,
    trace: "retain-on-failure",
    serviceWorkers: "block",
  },
  projects: [
    {
      name: "phone",
      testIgnore: /shots/,
      use: { viewport: { width: 390, height: 844 }, hasTouch: true },
    },
    { name: "desktop", testIgnore: /shots/, use: { viewport: { width: 1280, height: 800 } } },
    { name: "shots", testMatch: /shots\.spec\.ts/ },
    // The owner's browser, where scanning is involved: Playwright sees service workers in
    // Chromium alone, so the tests that need one stay there.
    {
      name: "firefox",
      testMatch: /(reader|scan|pressings)\.spec\.ts/,
      use: { browserName: "firefox", viewport: { width: 390, height: 844 } },
    },
    {
      name: "firefox-wide",
      testMatch: /(reader|scan|pressings)\.spec\.ts/,
      use: { browserName: "firefox", viewport: { width: 1280, height: 800 } },
    },
  ],
});
