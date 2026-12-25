// Plants one fault after another in the page and lists the tests that notice it.
// node faults.mjs [shard/of]
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";

const FAULTS = [
  ["a week at the end tells what people wanted in the week before", "src/page/words.ts",
    "people wanted ${ending.wanted[t]}. `", "people wanted ${ending.wanted[Math.max(t - 1, 0)]}. `"],
  ["the table shows next week's delivery", "src/page/account.ts",
    "arrived: log.transit[t]![0],", "arrived: log.transit[t]![1],"],
  ["the worker sends what people want with every message", "src/page/worker.ts",
    "say({ log: half.log(), ending: ask.lift ? half.ending() : null });",
    "say({ log: { ...half.log(), peek: demand.wanted } as never, ending: ask.lift ? half.ending() : null });"],
  ["the end comes before the visitor lifts the fog", "src/page/worker.ts",
    "ending: ask.lift ? half.ending() : null", "ending: half.over ? half.ending() : null"],
  ["a shelf counts as empty only if somebody wanted more", "src/page/halfyear.ts",
    "endedEmpty: played(log.endedEmpty),",
    "endedEmpty: played(log.endedEmpty).map((empty, t) => empty && demand.wanted[row]![t]! > played(log.sold)[t]!),"],
  ["no fog above an empty shelf", "src/page/picture.ts",
    "return week.endedEmpty ? topOf(board.from + k, week.start) - 2 : -Infinity;", "return -Infinity;"],
  ["fog above a shelf that had stock left", "src/page/picture.ts",
    "return week.endedEmpty ? topOf(board.from + k, week.start) - 2 : -Infinity;",
    "return topOf(board.from + k, week.start) - 2;"],
  ["a sold-out week is marked as if the number were known", "src/page/picture.ts",
    ': ["at least", number, "wanted"]', ': ["", number, "wanted"]'],
  ["missed sales look like sold ones", "src/page/picture.ts",
    'solid(striped(pen, wide), "rgb(130 40 0 / 20%)")', "sold"],
  ["the sentence names the wrong winner", "src/page/words.ts",
    "  return gap > 0\n", "  return gap < 0\n"],
  ["each empty shelf is said to have missed a sale", "src/page/words.ts",
    "if (hid < empty) {", "if (false as boolean) {"],
  ["the two errors have changed places", "src/page/words.ts",
    '[meanError(forecasts, "sold"), meanError(forecasts, "wanted")]',
    '[meanError(forecasts, "wanted"), meanError(forecasts, "sold")]'],
  ["another price changes nothing", "src/page/ending.ts",
    'stop.addEventListener("change", () => show(price));', 'stop.addEventListener("change", () => show(prices[0]!));'],
  ["two planners have changed places", "src/page/halfyear.ts",
    "none: bill(planners.none),\n          floor: bill(planners.floor),",
    "none: bill(planners.floor),\n          floor: bill(planners.none),"],
  ["the bars of missed sales are too short", "src/page/ending.ts",
    "${(100 * missed) / most}%", "${(90 * missed) / most}%"],
  ["nothing says that even the end can be too low", "src/page/main.ts",
    '$("limit").hidden = ending === null;', '$("limit").hidden = true;'],
  ["a changed data file is taken for the right one", "src/page/worker.ts",
    "await fetch(file, { integrity });", "await fetch(file);"],
  ["a worker that died is not replaced", "src/page/keeper.ts",
    "once(orders, lift).catch(() => once(orders, lift))", "once(orders, lift)"],
  ["the shop says it missed nobody although a shelf was empty", "src/page/main.ts",
    "const missed = log.endedEmpty.includes(true)", "const missed = log.endedEmpty.every(Boolean)"],
  ["on a phone the order bar covers the week", "src/page/main.ts",
    "  show(text);\n  reveal();", "  show(text);"],
  ["bars move although a visitor asked for no movement", "src/page/style.css",
    "* { transition: none !important; }", ""],
  ["one pack more is ordered than the button says", "src/page/main.ts",
    "const amount = order!;", "const amount = order! + 1;"],
  ["one pack too many is left over in the picture", "src/page/picture.ts",
    "stack(t, week.sold, week.start, kept);", "stack(t, week.sold, week.start + 1, kept);"],
  ["the report shows no fog", "src/page/ending.ts",
    "if (one.dark) draw(", "if (one.dark && false) draw("],
  ["the order form pops in once the shop has opened", "src/page/style.css",
    ".opening :is(.facts, form, .money, .key) { visibility: hidden; }", ".opening :is(.facts, form, .money, .key) { display: none; }"],
  ["a page that was thrown away starts again", "src/page/main.ts",
    "  const orders = savedOrders(product);", "  const orders: number[] = [];"],
  ["the forecast corrects sold-out weeks although the page says it believes them", "src/page/halfyear.ts",
    'let reader = newPlanner("none", { window, startLevel, target });', 'let reader = newPlanner("floor", { window, startLevel, target });'],
  ["the script measures before the styles are there", "src/page/picture.ts",
    "    if (!styled) return { short: false };\n", ""],
  ["the words on a button are put in anew under the mouse", "src/page/main.ts",
    "if ($(id).textContent !== words) $(id).textContent = words;", "$(id).textContent = words;"],
  ["the page shows another number than the study's files", "vite.config.ts",
    "safe(one.answer)", 'safe(one.answer.replace("3.8", "8.3"))'],
  ["a link into the code leads nowhere", "index.html",
    'docs/method.md">The method', 'docs/methods.md">The method'],
  ["a visitor's own few colours take the stripes from missed sales", "src/page/style.css",
    "  .bar i, .legend i, .unit, .unknown, .guess { forced-color-adjust: none; }\n", ""],
  ["a small pack stands at the end of a line, without its word", "src/page/style.css",
    ".beside { white-space: nowrap; }\n", ""],
  ["the font comes from another address", "src/page/style.css",
    'url("/fonts/archivo.woff2")', 'url("https://example.com/archivo.woff2")'],
  ["the page keeps quiet when something breaks", "src/page/main.ts", "$(\"trouble\").hidden = false;", "$(\"trouble\").hidden = true;"],
  ["the picture is drawn again and again while nothing changes", "src/page/main.ts", "void start();\n", "void start();\nsetInterval(draw, 250);\n"],
  ["the page itself loads what people wanted", "src/page/main.ts", "void start();\n", "void start();\nimport demandFile from \"../../bundle/demand.json?url\";\nvoid fetch(demandFile);\n"],
  ["no sentence comes up when the page's own script is missing", "src/page/style.css", ".opening .late { display: block; visibility: hidden; animation: late 0s 12s forwards; }\n", ""],
  ["without scripts the page says nothing", "index.html", "<noscript><p class=\"trouble\">", "<noscript><p class=\"trouble\" hidden>"],
  ["a browser that keeps nothing stops the shop", "src/page/saved.ts", "    return []; // storage can be switched off", "    throw new Error(\"no storage\");"],
  ["another product's orders stand in the log", "src/page/halfyear.ts", "ordered: played(log.ordered),", "ordered: log.ordered[(row + 1) % shop.rows.length]!.slice(log.since),"],
  ["the end can be asked for at any time", "src/engine/game.ts", "      if (week < weeks) throw new Error(\"the game isn't over: the fog stays\");\n", ""],
  ["a product that isn't there opens the first one", "src/page/halfyear.ts", "named < 0 ? openingRow(shop) : named", "Math.max(named, 0)"],
  ["the least that was sold is called the most", "src/page/words.ts", "Math.max(...log.before)", "Math.min(...log.before)"],
  ["a planner has a name that says the opposite", "src/page/words.ts", "\"Planner that corrects sold-out weeks\"", "\"Planner that believes sold-out weeks\""],
];

// Faults that no test of this round looks for, by name.
const without = new Set(existsSync("faults.without.json") ? JSON.parse(readFileSync("faults.without.json", "utf8")) : []);
const [shard, of] = (process.argv[2] ?? "1/1").split("/").map(Number);
const lines = [];

/** Builds the page as it is now and runs the tests. Gives the names of those that fail, and how many ran. */
function test() {
  execFileSync("npx", ["vite", "build", "--logLevel", "error"], { stdio: "inherit" });
  const run = spawnSync("npx", ["playwright", "test", "-c", "faults.config.ts"], {
    encoding: "utf8",
    maxBuffer: 1 << 28,
  });
  const report = JSON.parse(run.stdout.slice(run.stdout.indexOf("{")));
  const red = [];
  let ran = 0;
  const walk = (suite) => {
    for (const spec of suite.specs ?? []) {
      ran++;
      if (!spec.ok) red.push(`${suite.file.replace(/.*\//, "")} › ${spec.title}`);
    }
    for (const inner of suite.suites ?? []) walk(inner);
  };
  report.suites.forEach(walk);
  return { red, ran };
}

// With nothing planted no test may fail, or "noticed" would mean nothing.
const { red: control, ran } = test();
lines.push(`CONTROL nothing planted: ${ran} tests, ${control.length} failed\n${control.map((one) => `          ${one}`).join("\n")}`);
console.log(lines.at(-1));

FAULTS.filter(([name]) => !without.has(name)).forEach(([name, file, from, to], i) => {
  if (i % of !== shard - 1) return;
  const right = readFileSync(file, "utf8");
  if (right.split(from).length !== 2) throw new Error(`${name}: not found once in ${file}`);
  writeFileSync(file, right.replace(from, () => to));
  try {
    const { red } = test();
    lines.push(`${red.length ? "NOTICED" : "MISSED "} ${name}\n${red.map((one) => `          ${one}`).join("\n")}`);
  } finally {
    writeFileSync(file, right);
  }
  console.log(lines.at(-1));
});
console.log(`\n==== ${shard}/${of} ====\n${lines.join("\n")}`);
