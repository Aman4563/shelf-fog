import { defineConfig } from "@playwright/test";

// The page is built by faults.mjs. These tests need no reference from Python.
export default defineConfig({
  testDir: "tests",
  testMatch: ["page/fit.spec.ts", "page/fog.spec.ts", "page/motion.spec.ts", "page/play.spec.ts", "page/shelves.spec.ts", "page/trouble.spec.ts", "products.spec.ts", "halfyear.spec.ts"],
  grepInvert: /each planner does for its one shelf|each morning's season|half year equals Python|forecast's error is what|planners' bills are|with the season of 12 products|order the same at every price/,
  workers: 2,
  timeout: 60_000,
  maxFailures: process.env.CONTROL ? 0 : 2,
  reporter: "json",
});
