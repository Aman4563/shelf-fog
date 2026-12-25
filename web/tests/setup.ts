import { execFileSync } from "node:child_process";

import { ROOT } from "./data";

/** Python's own shop and planners write the reference afresh, so it can't go stale. */
export default function setup(): void {
  execFileSync("uv", ["run", "python", "scripts/make_reference.py", "web/.reference"], {
    cwd: ROOT,
    stdio: "inherit",
  });
}
