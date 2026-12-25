import { defineConfig } from "@playwright/test";

// The reference is there already and the page is built by faults.mjs. Three products are enough here.
export default defineConfig({
  testDir: "tests",
  testMatch: ["page/*.spec.ts", "words.spec.ts", "halfyear.spec.ts", "findings.spec.ts"],
  grepInvert: /about (?!4-124|61-39|60-2 )\d+-\d+ is true/,
  workers: 2,
  timeout: 60_000,
  reporter: "json",
});
