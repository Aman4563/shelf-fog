/**
 * What the study has published, for the last section of the page. `vite.config.ts` puts it there when
 * the page is built. The numbers are read from `docs/results/`. A file that says something for which
 * there are no words here stops the build.
 *
 * To add a result, write a function like `trainingLoss` and put it on the list of `findings`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

export interface Finding {
  question: string;
  answer: string;
  /** Where the whole result is, from the repository's root. */
  link: string;
}

interface Comparison {
  /** In percent. Below zero is cheaper. */
  change: number;
  /** The two intervals of the change, by product and by store. */
  ranges: [number, number][];
}

function need(right: boolean, what: string): asserts right {
  if (!right) throw new Error(`docs/results: ${what}`);
}

/** On how many shelves a printout rests. The page's words fit one year and one price of a missed sale. */
export function readScored(text: string): string {
  const scored = text.match(
    /^Scored: (\d{4}-\d\d-\d\d) to (\d{4}-\d\d-\d\d), (\d+) rows, lost sale at €([\d.]+)\./m,
  );
  need(scored !== null, "which year was scored?");
  const [, from, to, rows, lostSale] = scored;
  need(from === "2022-04-18" && to === "2023-04-10", "is it still one year?");
  need(rows === "599" && lostSale === "1.0", "which rows, at which price?");
  return rows;
}

/** The judged part of a printout of `eval/gate_loss.py`. */
function readJudge(text: string) {
  const rows = readScored(text);
  const part = text.match(/^1\. (.+)\n((?: {3}.+\n)+)/m);
  need(part !== null, "where is part 1?");
  const verdict = text.match(/^3\. ([A-Z ]+):/m)?.[1];
  need(verdict !== undefined, "where is the verdict?");
  const line =
    /^ {3}start [\d.]+: €[\d,.]+ against €[\d,.]+: ([+-][\d.]+)%, by product ([+-][\d.]+)% to ([+-][\d.]+)%, by store ([+-][\d.]+)% to ([+-][\d.]+)%$/gm;
  const comparisons = [...part[2]!.matchAll(line)].map((found): Comparison => {
    const [change, a, b, c, d] = found.slice(1).map(Number) as [number, number, number, number, number];
    return { change, ranges: [[a, b], [c, d]] };
  });
  return { rows, pair: part[1], verdict, comparisons };
}

const inWords = ["none", "one", "two", "three", "four"];

/** The two runs of the training loss that knows what an empty shelf means. */
export function trainingLoss(printouts: string[]): Finding {
  const runs = printouts.map(readJudge);
  for (const run of runs) {
    need(run.verdict === "NOT SHOWN TO HELP", `no words for the verdict "${run.verdict}"`);
    need(run.pair === 'count-trees with censored against trees with floor, tuner "share"', "which pair?");
    need(run.comparisons.length === 3, "three starts are compared");
    need(run.comparisons.every(({ change }) => change < 0), "no words for a dearer plan");
  }
  // A range that reaches zero can't tell the difference from chance.
  const chance = runs.map(
    (run) => run.comparisons.filter(({ ranges }) => ranges.some(([, high]) => high >= 0)).length,
  );
  need(chance.every((n) => n === chance[0] && n > 0), "no words for runs that differ");
  const less = runs.flatMap((run) => run.comparisons.map(({ change }) => -change));
  return {
    question: "Can a forecast learn more if it knows what an empty shelf means?",
    answer:
      `Not shown, in ${inWords[runs.length]} runs over ${runs[0]!.rows} such shelves. This was tried ` +
      `with boosted trees, not with the planners of this page. The plans of trees that knew it cost ` +
      `${Math.min(...less).toFixed(1)}% to ${Math.max(...less).toFixed(1)}% less than those of trees ` +
      `that only correct sold-out weeks. But in each run, ${inWords[chance[0]!]} of three comparisons ` +
      `could still be chance, and the rule written down before asked for all three.`,
    link: "docs/censored-loss.md",
  };
}

/** What a shop can watch in its own numbers, and whether to learn anew when they raise an alarm. */
export function alarms(printout: string): Finding {
  const rows = readScored(printout);
  const says = (line: string) => printout.split("\n").some((one) => one.trimStart().startsWith(line));
  need(
    says("1. REAL SALES, JUDGED: trees/floor/share that learns anew by alarms, against every 13 weeks"),
    "which pair?",
  );
  need(
    says("3. VERDICT: THE ALARM HARDLY WENT OFF, SO THIS SAYS NOTHING ABOUT REFITTING ON ALARMS:"),
    "no words for this verdict on the alarm",
  );
  need(says("NO NUMBER IS SHOWN TO BE WORTH WATCHING:"), "no words for a number worth watching");
  const watched = [...printout.matchAll(/^ {3}\S+ follows the extra cost of ([^;]+);/gm)];
  need(watched.every(([, whose]) => whose === "no planner"), "no words for a number that follows");
  need(watched.length in inWords && watched.length > 1, "how many numbers were tried?");
  return {
    question: "Can a shop’s own numbers show what it loses by not seeing all sales?",
    answer:
      `Not shown, in one year over ${rows} such shelves. Of ${inWords[watched.length]} numbers that a ` +
      `shop could watch, none was shown to follow that loss. Whether a model should learn anew when ` +
      `they raise an alarm stays open, because the alarm hardly went off.`,
    link: "docs/alarms.md",
  };
}

export function findings(root: string): Finding[] {
  const read = (file: string) => readFileSync(join(root, "docs/results", file), "utf8");
  return [
    trainingLoss([
      read("censored-loss/first-run/judge.txt"),
      read("censored-loss/second-run/judge.txt"),
    ]),
    alarms(read("alarms/judge.txt")),
  ];
}
