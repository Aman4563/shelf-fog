import { defineConfig } from "@playwright/test";

/** These two take the time. */
const TIMED = /(speed|page\/answer)\.spec\.ts/;

// Only speed.spec.ts and the tests in page/ open a browser. All others run in Node.
export default defineConfig({
  testDir: "tests",
  globalSetup: "./tests/setup.ts",
  workers: 2,
  reporter: "list",
  forbidOnly: !!process.env.CI,
  projects: [
    { name: "chromium", use: { browserName: "chromium" }, testIgnore: TIMED },
    // Safari opens a page and counts a click in its own way, and each of the two has broken this page.
    {
      name: "webkit",
      use: { browserName: "webkit" },
      testMatch: /page\/(?!truth|answer).+\.spec\.ts/, // what the page says is the same everywhere
      timeout: 90_000, // it is slow where it has no graphics card
    },
    // They come last and one after the other, so that nothing runs beside them.
    {
      name: "timed",
      use: { browserName: "chromium" },
      testMatch: TIMED,
      workers: 1,
      dependencies: ["chromium", "webkit"],
    },
  ],
});
