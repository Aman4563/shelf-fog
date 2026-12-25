import { defineConfig } from "@playwright/test";

// Only speed.spec.ts opens a browser. All other tests run the engine in Node.
export default defineConfig({
  testDir: "tests",
  globalSetup: "./tests/setup.ts",
  workers: 2,
  reporter: "list",
  forbidOnly: !!process.env.CI,
});
