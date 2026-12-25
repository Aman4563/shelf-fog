import { defineConfig } from "@playwright/test";

// Only speed.spec.ts and the tests in page/ open a browser. All others run in Node.
export default defineConfig({
  testDir: "tests",
  globalSetup: "./tests/setup.ts",
  workers: 2,
  reporter: "list",
  forbidOnly: !!process.env.CI,
});
