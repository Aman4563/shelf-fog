/** What the page says about the study: read from the published files, never typed. */
import { expect, test } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { findings, readJudge, trainingLoss } from "../findings";
import { ROOT } from "./data";

const RUNS = ["first-run", "second-run"].map((run) =>
  readFileSync(join(ROOT, "docs/results/censored-loss", run, "judge.txt"), "utf8"),
);
const [first, second] = RUNS as [string, string];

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
  const [{ question, answer, link }] = findings(ROOT) as [ReturnType<typeof trainingLoss>];
  expect(question).toBe("Can a forecast learn more if it knows what an empty shelf means?");
  expect(changes).toHaveLength(6);
  expect(answer).toContain("Not shown, in two runs over 599 such shelves.");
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
  expect(() => readJudge("")).toThrow();
});
