// Runs the leak test with an answer that comes later the more sales were missed, in three sizes.
import { execFileSync, spawnSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
const file = "src/page/worker.ts";
const right = readFileSync(file, "utf8");
const say = "    say({ log: half.log(), ending: ask.lift ? half.ending() : null });\n";
if (right.split(say).length !== 2) throw new Error("not found once");
for (const each of [0, 40, 5, 2]) {
  const wait = `    const seen = half.log();
    const last = seen.sold.length - 1;
    const missed = last < 0 ? 0 : demand.wanted[Math.max(shop.rows.indexOf(seen.product), 0)]![last]! - seen.sold[last]!;
    await new Promise((done) => setTimeout(done, ${each} * missed));
`;
  writeFileSync(file, each ? right.replace(say, () => wait + say) : right);
  execFileSync("npx", ["vite", "build", "--logLevel", "error"], { stdio: "inherit" });
  const run = spawnSync("npx", ["playwright", "test", "-c", "words.config.ts", "tests/page/fog.spec.ts", "-g", "40 more people"], { encoding: "utf8" });
  const said = run.stdout.replace(/\u001b\[[0-9;]*[A-Za-z]/g, "").split("\n");
  console.log(`==== ${each} ms later for each sale missed -> exit ${run.status}`);
  console.log(said.filter((line) => /^\s+\d+ (passed|failed)|^\s+\d+\) |^\s+Error:|Received:|Expected|Test timeout/.test(line)).join("\n"));
}
writeFileSync(file, right);
