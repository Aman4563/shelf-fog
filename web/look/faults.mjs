// Plants one fault after another in the page and lists the tests that notice it: node look/faults.mjs [shard/of]
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { FAULTS } from "./list.mjs";

const [shard, of] = (process.argv[2] ?? "1/1").split("/").map(Number);
/** Only those whose names hold one of these words, if there is such a file. */
const ONLY = existsSync("look/only.txt") ? RegExp(readFileSync("look/only.txt", "utf8").trim()) : /./;
const lines = [];

/** Builds the page as it is now and runs the tests. Gives the names of those that fail, and how many ran. */
function test(control = "") {
  execFileSync("npx", ["vite", "build", "--logLevel", "error"], { stdio: "inherit" });
  const run = spawnSync("npx", ["playwright", "test", "-c", "faults.config.ts"], { encoding: "utf8", maxBuffer: 1 << 28, env: { ...process.env, CONTROL: control } });
  const report = JSON.parse(run.stdout.slice(run.stdout.indexOf("{")));
  const red = [];
  let ran = 0;
  const walk = (suite) => {
    for (const spec of suite.specs ?? []) {
      const results = spec.tests.flatMap((one) => one.results);
      if (results.length === 0 || results.every(({ status }) => status === "skipped" || status === "interrupted")) continue;
      ran++;
      const why = results.flatMap(({ errors }) => errors ?? [])[0]?.message ?? "";
      const plain = why.replace(/\u001b\[[0-9;]*m/g, "").replace(/data:image\S+/g, "(picture)").split("\n").filter(Boolean).slice(0, 4).join(" | ");
      if (!spec.ok) red.push(`${suite.file.replace(/.*\//, "")} › ${spec.title}\n              ${plain.slice(0, 260)}`);
    }
    for (const inner of suite.suites ?? []) walk(inner);
  };
  report.suites.forEach(walk);
  return { red, ran };
}

/** A fault is a list of edits: file, old text, new text, and so on. */
const editsOf = ([, ...parts]) => Array.from({ length: parts.length / 3 }, (_, i) => parts.slice(3 * i, 3 * i + 3));

// With nothing planted no test may fail, or "noticed" would mean nothing.
const { red: control, ran } = test("yes");
lines.push(`CONTROL nothing planted: ${ran} tests, ${control.length} failed\n${control.map((one) => `          ${one}`).join("\n")}`);
console.log(lines.at(-1));

FAULTS.filter(([name]) => ONLY.test(name)).forEach((fault, i) => {
  if (i % of !== shard - 1) return;
  const before = new Map();
  try {
    for (const [file, from, to] of editsOf(fault)) {
      const text = readFileSync(file, "utf8");
      if (!before.has(file)) before.set(file, text);
      if (text.split(from).length !== 2) throw new Error(`${fault[0]}: not found once in ${file}`);
      writeFileSync(file, text.replace(from, () => to));
    }
    const { red } = test();
    lines.push(`${red.length ? "NOTICED" : "MISSED "} ${fault[0]}\n${red.map((one) => `          ${one}`).join("\n")}`);
  } finally {
    for (const [file, right] of before) writeFileSync(file, right);
  }
  console.log(lines.at(-1));
});
console.log(`\n==== ${shard}/${of} ====\n${lines.join("\n")}`);
