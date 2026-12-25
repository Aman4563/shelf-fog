/** Every number of every week, in this language and in Python. Equal to the last bit. */
import { expect, test } from "@playwright/test";

import type { Result } from "../src/engine/game";
import { mean, sum, sumDown, weekNumber, wholeUnits } from "../src/engine/numbers";
import { newPlanner, repair } from "../src/engine/planner";
import { bundledDemand, bundledShop, game12, histories, VIEWS, type Case } from "./data";
import { logged, playAll, playCase } from "./play";

const reference = histories();

function same(found: Result, wanted: Pick<Case, "visitor" | "planners">, what: string): void {
  expect(logged(found.visitor.log), `${what}: the visitor's log`).toEqual(wanted.visitor.log);
  expect(found.visitor.ledger, `${what}: the visitor's ledger`).toEqual(wanted.visitor.ledger);
  for (const view of VIEWS) {
    const mine = found.planners[view];
    const theirs = wanted.planners[view];
    const where = `${what}, ${view}`;
    expect(mine.forecast, `${where}: forecast`).toEqual(theirs.forecast);
    expect(mine.level, `${where}: level`).toEqual(theirs.level);
    expect(logged(mine.log), `${where}: log`).toEqual(theirs.log);
    expect(mine.ledger, `${where}: ledger`).toEqual(theirs.ledger);
  }
}

test("200 made-up shops", () => {
  expect(reference.histories).toHaveLength(200);
  reference.histories.forEach((found, number) => same(playCase(found), found, `shop ${number}`));
});

test("orders that land on a half", () => {
  same(playCase(reference.halves), reference.halves, "halves");
});

test("the case worked out by hand", () => {
  const found = playCase(reference.hand);
  same(found, reference.hand, "hand");
  const { log, ledger } = found.visitor;
  expect(log.shelf[0]!.slice(1)).toEqual([2, 1, 1, 0]);
  expect(ledger.lost[0]).toEqual([0, 0, 0, 3]);
  expect(ledger.cost[0]!.reduce((a, b) => a + b)).toBe(38);
});

test("the 12 rows of the data file, for each cost of a lost sale", () => {
  const games = game12();
  expect(games.map((game) => game.lost)).toEqual([10, 4, 2]);
  for (const game of games) {
    const found = playAll(bundledShop(), bundledDemand(), game.lost, game.orders);
    same(found, game, `lost sale at ${game.lost}`);
  }
});

test("half to even", () => {
  expect([0.5, 1.5, 2.5, 3.5, 2.4999999999999996, -0.5, -3].map(wholeUnits)).toEqual([
    0, 2, 2, 4, 2, 0, 0,
  ]);
});

test("a week belongs to the year of its Thursday", () => {
  expect(weekNumber("2025-12-29", 0)).toBe(1);
  expect(weekNumber("2020-12-28", 0)).toBe(53);
});

// The same case as in Python's test_repair.py.
test("floor takes a forecast of exactly 0 for a forecast", () => {
  const log = {
    rows: ["0-1"],
    firstWeek: "2024-01-01",
    since: 1,
    sold: [[4, 2]],
    endedEmpty: [[false, true]],
    notObserved: [[false, false]],
    nothingToSell: [[false, false]],
    ordered: [[0, 0]],
    shelf: [[0, 0, 0]],
    transit: [Array.from({ length: 3 }, (): [number, number] => [0, 0])],
  };
  const settings = { window: 26, startLevel: 1.5, target: 0.5 };
  const planner = { ...newPlanner("floor", settings), issued: [[0]], levels: [1.5] };
  expect(repair(log, planner).values).toEqual([[4, 2]]);
});

test("sums in the order of NumPy", () => {
  for (const line of reference.sums.lines) {
    expect(sum(line.values), `${line.values.length} numbers`).toBe(line.sum);
    expect(mean(line.values)).toBe(line.mean);
  }
  for (const table of reference.sums.tables) expect(sumDown(table.values)).toEqual(table.down);
});
