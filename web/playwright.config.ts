import { defineConfig } from "@playwright/test";

// Only speed.spec.ts and the tests in page/ open a browser. All others run in Node.
export default defineConfig({
  testDir: "tests",
  globalSetup: "./tests/setup.ts",
  workers: 2,
  reporter: "list",
  forbidOnly: !!process.env.CI,
  projects: [
    { name: "chromium", use: { browserName: "chromium" } },
    // Safari opens a page and counts a click in its own way, and each of the two has broken this page.
    {
      name: "webkit",
      use: { browserName: "webkit" },
      testMatch: /page\/(?!truth).+\.spec\.ts/, // what the page says is the same everywhere
      timeout: 90_000, // it is slow where it has no graphics card
    },
  ],
});
