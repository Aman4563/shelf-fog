import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { build } from "vite";

import { ROOT } from "./data";

/** Python's own shop and planners write the reference afresh, so it can't go stale. So does Vite. */
export default async function setup(): Promise<void> {
  execFileSync("uv", ["run", "python", "scripts/make_reference.py", "web/.reference"], {
    cwd: ROOT,
    stdio: "inherit",
  });
  await build({ configFile: join(ROOT, "web/vite.config.ts"), logLevel: "warn" });
}
