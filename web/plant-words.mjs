// Runs the test on the words above the shelf as the page is, then with the fog behind each word in turn.
import { execFileSync, spawnSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
const file = "src/page/picture.ts";
const right = readFileSync(file, "utf8");
const all = '".mark, .what, .banner, #head, .lead:not([hidden])"';
if (right.split(all).length !== 2) throw new Error("not found once");
for (const without of ["", ".mark, ", ".what, ", ".banner, ", "#head, "]) {
  writeFileSync(file, right.replace(all, all.replace(without, "")));
  execFileSync("npx", ["vite", "build", "--logLevel", "error"], { stdio: "inherit" });
  const run = spawnSync("npx", ["playwright", "test", "-c", "words.config.ts", "tests/page/fit.spec.ts", "-g", "words above the shelf"], { encoding: "utf8" });
  const said = run.stdout.replace(/\u001b\[[0-9;]*[A-Za-z]/g, "").split("\n");
  console.log(`==== fog behind: ${without || "nothing"} -> exit ${run.status}`);
  console.log(said.filter((line) => /^\s+\d+ (passed|failed)|^\s+\d+\) |^\s+Error:|Received:|Expected/.test(line)).join("\n"));
}
writeFileSync(file, right);
