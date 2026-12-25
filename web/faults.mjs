// Plants one fault after another in the page and lists the tests that notice it.
// node faults.mjs [shard/of]
// Runs in web/, with faults.config.ts beside it and faults.yml in .github/workflows/. faults.without.json
// can name faults to leave out.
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
    'let reader = newPlanner("none", ', 'let reader = newPlanner("floor", '],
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
  ["the visitor gets the next product's shelf", "src/page/halfyear.ts", "oneShelf(shop, demand, row)", "oneShelf(shop, demand, (row + 1) % shop.rows.length)"],
  // Two guards hold the end back. With one of them gone nothing changes, so both go.
  ["the end can be asked for at any time", "src/engine/game.ts", "      if (week < weeks) throw new Error(\"the game isn't over: the fog stays\");\n", "",
    "src/engine/shop.ts", "      if (now < weeks) throw new Error(\"the game isn't over: the account stays closed\");\n", ""],
  ["a product that isn't there opens the first one", "src/page/halfyear.ts", "named < 0 ? openingRow(shop) : named", "Math.max(named, 0)"],
  ["the least that was sold is called the most", "src/page/words.ts", "Math.max(...log.before)", "Math.min(...log.before)"],
  ["two planners know each other's season", "src/page/study.ts",
    "none: of(planners.none), floor: of(planners.floor)", "none: of(planners.floor), floor: of(planners.none)"],
  ["a planner knows the week that is still to come", "src/page/study.ts",
    "averages.slice(0, before + week)", "averages.slice(0, before + week + 1)"],
  ["a planner's season is a week late", "src/page/study.ts",
    "averages.slice(0, before + week)", "averages.slice(0, before + week - 1)"],
  ["the averages behind the season are rounded to six digits", "src/page/study.ts",
    "averages.slice(0, before + week)", "averages.slice(0, before + week).map((one) => Number(one.toPrecision(6)))"],
  ["the levels of the orders are a week early", "src/engine/planner.ts",
    "shared ? shared.levels[asked]! : own()", "shared ? shared.levels[Math.min(asked + 1, 25)]! : own()"],
  ["the planners learn the season from the one shelf alone", "src/page/halfyear.ts",
    "oneShelf(shop, demand, row), price, known)", "oneShelf(shop, demand, row), price)"],
  ["the forecast from the visitor's record expects the season of the planner that sees missed sales", "src/page/halfyear.ts",
    "}, known.none);", '}, known["all-sales"]);'],
  ["the forecast from the visitor's record learns the season from this one shelf", "src/page/halfyear.ts",
    "}, known.none);", "});"],
  ["a changed file of what the planners know is taken for the right one", "src/page/worker.ts",
    "load<StudyData>(studyFile, STUDY_INTEGRITY)", 'load<StudyData>(studyFile, "")'],
  ["the page itself loads what the planners know", "src/page/main.ts",
    "void start();\n", "void start();\nimport studyFile from \"../../bundle/study.json?url\";\nvoid fetch(studyFile);\n"],
  ["the first picture comes only when the shop has answered", "src/page/main.ts",
    "measure();\nnew ResizeObserver(() => requestAnimationFrame(measure)).observe($(\"scene\"));\nvoid document.fonts.ready.then(measure);\n", ""],
  ["two equal bills are called about the same", "src/page/words.ts",
    "  if (gap === 0) {\n", "  if (false as boolean) {\n"],
  ["the heading promises that the price decides", "index.html",
    "Does it matter what the record hides?", "Does it matter? That depends on what a missed sale costs."],
  ["the page names another number of shelves", "index.html",
    "from all 599 shelves of the study, which", "from all 12 shelves of the study, which"],
  ["a planner has a name that says the opposite", "src/page/words.ts", "\"Planner that corrects sold-out weeks\"", "\"Planner that believes sold-out weeks\""],
  ["each missing file is called the sales file", "src/page/main.ts", "A data file is missing", "The sales file is missing"],
  // ---- the one shelf in its place, and the small repairs beside it ----
  ["the answer comes later the more sales were missed", "src/page/worker.ts",
    "    say({ log: half.log(), ending: ask.lift ? half.ending() : null });\n",
    `    const seen = half.log();
    const last = seen.sold.length - 1;
    const missed = last < 0 ? 0 : demand.wanted[Math.max(shop.rows.indexOf(seen.product), 0)]![last]! - seen.sold[last]!;
    await new Promise((done) => setTimeout(done, 40 * missed));
    say({ log: half.log(), ending: ask.lift ? half.ending() : null });\n`],
  ["'never more than' looks at the last 6 of the 13 weeks", "src/page/words.ts",
    "Math.max(...log.before)", "Math.max(...log.before.slice(-6))"],
  ["the line that tells each week is not read out", "index.html", 'id="said" role="status"', 'id="said"'],
  ["who paid as much as a planner is told they paid less than all three", "src/page/words.ts",
    "cost(bills.you) < cost(bills[view])", "cost(bills.you) <= cost(bills[view])"],
  ["who paid less than one planner is told they paid less than all three", "src/page/words.ts",
    "PLANNERS.every((view) => cost(bills.you)", "PLANNERS.some((view) => cost(bills.you)"],
  ["nothing says that the visitor paid less than all three planners", "src/page/ending.ts",
    '$("won").textContent = won(ending, price, holdCost);', '$("won").textContent = "";'],
  ["the sums of all shelves stay those of the first price", "src/page/ending.ts",
    "everywhere(ending, price, holdCost)", "everywhere(ending, prices[0]!, holdCost)"],
  ["the planners' saving on all shelves is measured by their own bill", "src/page/words.ts",
    "(100 * (paid - same)) / same", "(100 * (paid - same)) / paid"],
  ["on all shelves the wrong planner paid less", "src/page/words.ts",
    "      : gap > 0\n", "      : gap < 0\n"],
  ["on all shelves a gap of 5% hardly matters", "src/page/words.ts", "< 3 * all;", "< 6 * all;"],
  ["sums in whole euros are cut off, not rounded", "src/page/words.ts",
    "Math.round(tenths / 10).toLocale", "Math.floor(tenths / 10).toLocale"],
  ["what the season did on all shelves is said of this one", "src/page/words.ts",
    "dearer(bills, withoutSeason)", "dearer(opened.planners, opened.withoutSeason)"],
  ["the planners that paid less with the season are counted", "src/page/words.ts",
    "cost(paid[view]) > cost(without[view])", "cost(paid[view]) < cost(without[view])"],
  ["the bills without the season are those of the first product", "src/page/halfyear.ts",
    "study.withoutSeason[shop.rows[row]!]!", "study.withoutSeason[shop.rows[0]!]!"],
  ["the yardstick sounds as if it knew the future", "src/page/words.ts",
    'about: "week by week, afterwards; no shop can"', 'about: "knows what people will want"'],
  ["the button lifts the fog right after the last order", "src/page/main.ts", "const PAUSE = 500;", "const PAUSE = 0;"],
  ["half a second after the last order, the next click of a busy finger lifts the fog", "src/page/main.ts",
    "if (performance.now() < resting) resting = performance.now() + PAUSE;", "if (performance.now() < resting) return;"],
  ["the key explains orange bars that aren't there", "src/page/ending.ts",
    '$("orange").hidden = $("bydemand").querySelector("[fill=\'url(#missed)\']") === null;', '$("orange").hidden = false;'],
  ["the key doesn't explain the hatched bars", "src/page/ending.ts",
    '$("hatched").hidden = $("bysales").querySelector("[fill=\'url(#mist)\']") === null;', '$("hatched").hidden = true;'],
  ["a visitor's own few colours take the line of the forecast away", "src/page/style.css",
    "  .half .zero { fill: CanvasText; }\n", ""],
  ["a visitor's own few colours take the dash before \"forecast\" away", "src/page/style.css",
    "  .line::before { background: CanvasText; }\n", ""],
  ["the link for somebody in a hurry leads nowhere", "index.html", 'href="#short"', 'href="#brief"'],
  ["fog lies behind the new link", "src/page/picture.ts", '".mark, .what, .banner', '".mark, .banner'],
  ["nothing says that starting again brings the same half year", "index.html",
    '<small id="same">the same half year</small>', '<small id="same"></small>'],
  ["the study's trees are taken for the planners of the page", "findings.ts",
    "not with the planners of this page", "like the planners of this page"],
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

/** A fault is a list of edits: file, old text, new text, and so on. */
const editsOf = ([, ...parts]) => Array.from({ length: parts.length / 3 }, (_, i) => parts.slice(3 * i, 3 * i + 3));
const planted = FAULTS.filter(([name]) => !without.has(name));
for (const fault of planted) {
  for (const [file, from] of editsOf(fault)) {
    if (readFileSync(file, "utf8").split(from).length !== 2) throw new Error(`${fault[0]}: not found once in ${file}`);
  }
}
if (process.argv[2] === "check") {
  console.log(`${planted.length} faults, each found once`);
  process.exit();
}

// With nothing planted no test may fail, or "noticed" would mean nothing.
const { red: control, ran } = test();
lines.push(`CONTROL nothing planted: ${ran} tests, ${control.length} failed\n${control.map((one) => `          ${one}`).join("\n")}`);
console.log(lines.at(-1));

planted.forEach((fault, i) => {
  if (i % of !== shard - 1) return;
  const edits = editsOf(fault).map((edit) => [...edit, readFileSync(edit[0], "utf8")]);
  for (const [file, from, to, right] of edits) writeFileSync(file, right.replace(from, () => to));
  try {
    const { red } = test();
    lines.push(`${red.length ? "NOTICED" : "MISSED "} ${fault[0]}\n${red.map((one) => `          ${one}`).join("\n")}`);
  } finally {
    for (const [file, , , right] of edits) writeFileSync(file, right);
  }
  console.log(lines.at(-1));
});
console.log(`\n==== ${shard}/${of} ====\n${lines.join("\n")}`);
