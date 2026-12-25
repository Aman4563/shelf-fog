/** What the page says about the study: read from the published files, never typed. */
import { expect, test } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { alarms, findings, readScored, trainingLoss } from "../findings";
import { ROOT } from "./data";

const RUNS = ["first-run", "second-run"].map((run) =>
  readFileSync(join(ROOT, "docs/results/censored-loss", run, "judge.txt"), "utf8"),
);
const [first, second] = RUNS as [string, string];
const ALARMS = readFileSync(join(ROOT, "docs/results/alarms/judge.txt"), "utf8");

test("the numbers of the training loss are those of the published files", () => {
  // Another way to the same numbers: every percentage on the lines that begin with a start and a cost.
  const lines = RUNS.map((text) =>
    text
      .slice(text.indexOf("\n1. "), text.indexOf("\n2. "))
      .split("\n")
      .filter((line) => line.includes(" by store "))
      .map((line) => [...line.matchAll(/([+-]\d+\.\d)%/g)].map(([, n]) => Number(n))),
  );
  const changes = lines.flat().map(([change]) => -change!);
  const { question, answer, link } = findings(ROOT)[0]!;
  expect(question).toBe("Can a forecast learn more if it knows what an empty shelf means?");
  expect(changes).toHaveLength(6);
  expect(answer).toContain("Not shown, in two runs over 599 such shelves.");
  // The judged pair are trees, and what holds for them says nothing about this page's planners.
  for (const text of RUNS) expect(text).toContain("1. count-trees with censored against trees with floor");
  expect(answer).toContain("This was tried with boosted trees, not with the planners of this page.");
  expect(answer).toContain(
    `cost ${Math.min(...changes).toFixed(1)}% to ${Math.max(...changes).toFixed(1)}% less`,
  );
  // "In each run, one of the three comparisons could be chance": one range that reaches above zero.
  for (const run of lines) {
    expect(run).toHaveLength(3);
    expect(run.filter((numbers) => numbers.some((n) => n > 0))).toHaveLength(1);
  }
  expect(answer).toContain("in each run, one of three comparisons could still be chance");
  expect(existsSync(join(ROOT, link))).toBe(true);
});

test("a file that says something else stops the build", () => {
  expect(() => trainingLoss([first, second])).not.toThrow();
  const broken: [string, string][] = [
    ["3. NOT SHOWN TO HELP:", "3. HELPS:"],
    ["599 rows", "598 rows"],
    ["lost sale at €1.0", "lost sale at €0.4"],
    ["start 2: €46,327.4 against €48,175.8: -3.8%", "start 2: €50,327.4 against €48,175.8: +4.5%"],
    ["   start 1: €43,373.4 against", "   from 1: €43,373.4 against"],
    ["by store -6.3% to +1.7%", "by store -6.3% to -1.7%"],
    ["2022-04-18 to 2023-04-10", "2022-04-18 to 2024-04-08"],
    ["1. count-trees with censored", "1. count-trees with drop"],
  ];
  for (const [was, is] of broken) {
    expect(second, was).toContain(was);
    expect(() => trainingLoss([first, second.replace(was, is)]), is).toThrow();
  }
  expect(() => readScored("")).toThrow();
});

test("what a shop can watch, and the alarm, are told as the published file has it", () => {
  // Another way to the same verdicts: each planner's line for each number, from each of three starts.
  const lines = [
    ...ALARMS.matchAll(/^ {3}(\S+), start ([\d.]+), (\S+): .*; follows: (yes|not shown)$/gm),
  ];
  const [planners, starts, numbers] = [1, 2, 3].map((k) => [...new Set(lines.map((line) => line[k]!))]);
  expect([planners!.length, starts!.length, numbers!.length]).toEqual([4, 3, 4]);
  expect(lines).toHaveLength(4 * 3 * 4);
  for (const number of numbers!) {
    for (const planner of planners!) {
      const said = lines.filter((line) => line[1] === planner && line[3] === number).map((line) => line[4]);
      expect(said, `${number} for ${planner}`).toContain("not shown"); // it must follow from every start
    }
  }
  const inTime = ALARMS.match(/refits of the trigger in time to change a cost: (\d+), (\d+), (\d+)/)!;
  expect(Math.min(...inTime.slice(1).map(Number))).toBeLessThan(2); // the rule asks for two from each start

  const { question, answer, link } = findings(ROOT)[1]!;
  expect(question).toBe("Can a shop’s own numbers show what it loses by not seeing all sales?");
  expect(answer).toBe(
    "Not shown, in one year over 599 such shelves. Of four numbers that a shop could watch, none was " +
      "shown to follow that loss. Whether a model should learn anew when they raise an alarm stays " +
      "open, because the alarm hardly went off.",
  );
  expect(link).toBe("docs/alarms.md");
  expect(existsSync(join(ROOT, link))).toBe(true);
});

test("another verdict on what to watch, or on the alarm, stops the build", () => {
  expect(() => alarms(ALARMS)).not.toThrow();
  const broken: [string, string][] = [
    ["NO NUMBER IS SHOWN TO BE WORTH WATCHING:", "WORTH WATCHING IS censored:"],
    ["censored follows the extra cost of no planner;", "censored follows the extra cost of average/none;"],
    ["3. VERDICT: THE ALARM HARDLY WENT OFF, SO THIS SAYS NOTHING", "3. VERDICT: THE TRIGGER SHIPS, SO THIS SAYS MUCH"],
    ["1. REAL SALES, JUDGED: trees/floor/share", "1. REAL SALES, JUDGED: trees/none/share"],
    ["599 rows", "598 rows"],
    ["lost sale at €1.0", "lost sale at €0.4"],
    ["2022-04-18 to 2023-04-10", "2022-04-18 to 2024-04-08"],
  ];
  for (const [was, is] of broken) {
    expect(ALARMS, was).toContain(was);
    expect(() => alarms(ALARMS.replace(was, is)), is).toThrow();
  }
});
