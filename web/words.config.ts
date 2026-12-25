export default {
  testDir: "tests",
  workers: 2,
  timeout: 90_000,
  reporter: "line",
  projects: [
    { name: "chromium", use: { browserName: "chromium" } },
    { name: "webkit", use: { browserName: "webkit" } },
  ],
};
