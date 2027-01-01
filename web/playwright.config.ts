import { defineConfig } from "@playwright/test";

// Run by scripts/ci/e2e.sh, which starts the servers and sets the addresses.
export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  retries: 0,
  forbidOnly: true,
  globalTimeout: 70 * 60 * 1000,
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
    { name: "desktop", testIgnore: /shots|old-app/, use: { viewport: { width: 1280, height: 800 } } },
    { name: "shots", testMatch: /shots\.spec\.ts/ },
    // The owner's browser, where scanning or losing the connection is involved. The
    // connection is taken away by a relay, which needs nothing from the service worker.
    {
      name: "firefox",
      testMatch:
        /(bgg-off|covers|games|keys|old-app|picker|plays|reader|scan|pressings|lost|offline|statuses|steam|still|types)\.spec\.ts/,
      use: { browserName: "firefox", viewport: { width: 390, height: 844 } },
    },
    {
      name: "firefox-wide",
      testMatch: /(covers|games|keys|picker|plays|reader|scan|pressings|lost|statuses|steam|still|types)\.spec\.ts/,
      use: { browserName: "firefox", viewport: { width: 1280, height: 800 } },
    },
  ],
});
