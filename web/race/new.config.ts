import { defineConfig } from "@playwright/test";
export default defineConfig({ testDir: "../tests/page", workers: 2, timeout: 60_000, reporter: "line" });
