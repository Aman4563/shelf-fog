/** Until a game has ended, it gives out only what the visitor's own shop log holds. */
import { expect, test } from "@playwright/test";

import { createGame, type DemandData, type Game } from "../src/engine/game";
import { createShop } from "../src/engine/shop";
import { bundledDemand, bundledShop } from "./data";
import { playAll } from "./play";

const shop = bundledShop();
const demand = bundledDemand();
const orders = shop.rows.map((_, row) =>
  Array.from({ length: shop.weeksPlayed }, (_, week) => (row * 3 + week * 5) % 9),
);
const next = (game: Game) => orders.map((row) => row[game.week]!);

/** All that can be read off a game, with every method that takes nothing. */
function visible(game: Game): string {
  return JSON.stringify([Object.entries(game), game.log(), game.week, game.weeks, game.over]);
}

test("a running game holds nothing but the log", () => {
  const game = createGame(shop, demand, 10);
  while (!game.over) {
    expect(Object.keys(game).sort()).toEqual(["log", "order", "over", "result", "week", "weeks"]);
    expect(Object.keys(game.log()).sort()).toEqual([
      "endedEmpty",
      "firstWeek",
      "notObserved",
      "nothingToSell",
      "ordered",
      "rows",
      "shelf",
      "since",
      "sold",
      "transit",
    ]);
    expect(() => game.result()).toThrow("isn't over");
    expect(game.order(next(game))).toBeUndefined();
  }
  expect(game.result().wanted).toEqual(demand.wanted);
});

test("demand behind an empty shelf changes nothing that a running game gives out", () => {
  const plain = createGame(shop, demand, 10);
  const more: DemandData = { wanted: demand.wanted.map((row) => [...row]) };
  while (!plain.over) {
    const week = plain.week;
    plain.order(next(plain));
    const log = plain.log();
    // Where the shelf is bare the next morning. Not by the log's own mark, which is under test.
    log.shelf.forEach((row, i) => {
      if (row[log.since + week + 1] === 0) more.wanted[i]![week]! += 40;
    });
  }
  expect(more.wanted).not.toEqual(demand.wanted);
  const a = createGame(shop, demand, 10);
  const b = createGame(shop, more, 10);
  while (!a.over) {
    expect(visible(b)).toBe(visible(a));
    a.order(next(a));
    b.order(next(b));
  }
  // The end lifts the fog, and the planner that saw all sales did see the difference.
  expect(b.result().planners["all-sales"]).not.toEqual(a.result().planners["all-sales"]);
});

test("later demand changes nothing that was given out before", () => {
  for (const from of [0, 5, 20]) {
    const other = { wanted: demand.wanted.map((row) => row.map((n, t) => (t < from ? n : n + 7))) };
    const a = createGame(shop, demand, 4);
    const b = createGame(shop, other, 4);
    while (a.week < from) {
      expect(visible(b)).toBe(visible(a));
      a.order(next(a));
      b.order(next(b));
    }
    expect(visible(b)).toBe(visible(a));
  }
});

test("a refused order changes nothing", () => {
  const game = createGame(shop, demand, 10);
  game.order(next(game));
  const before = visible(game);
  for (const bad of [[1], shop.rows.map(() => -1), shop.rows.map(() => 1.5)]) {
    expect(() => game.order(bad)).toThrow("order");
  }
  expect(visible(game)).toBe(before);
  while (!game.over) game.order(next(game));
  expect(() => game.order(next(game))).toThrow("over");
  expect(game.result()).toEqual(playAll(shop, demand, 10, orders));
});

test("what a page is handed is a copy", () => {
  const game = createGame(shop, demand, 10);
  const before = visible(game);
  const log = game.log() as unknown as { sold: number[][]; shelf: number[][] };
  log.sold[0]![0] = 999;
  log.shelf[0]!.fill(999);
  expect(visible(game)).toBe(before);
});

test("the shop keeps its ledger until the last week was played", () => {
  const one = createShop({
    wanted: [[5, 5]],
    stock: { shelf: [1], transit: [[0, 0]] },
    holdCost: 2,
    lostSaleCost: 10,
  });
  expect(Object.keys(one).sort()).toEqual(["ledger", "periodsLeft", "step", "stock"]);
  expect(Object.keys(one.step([0])).sort()).toEqual([
    "endedEmpty",
    "notObserved",
    "nothingToSell",
    "sold",
  ]);
  expect(() => one.ledger()).toThrow("isn't over");
  one.step([0]);
  expect(one.ledger().lost).toEqual([[4, 5]]);
});

test("orders above Python's limit are refused, on their way too", () => {
  const setup = (next: number, later: number) => ({
    wanted: [[0]],
    stock: { shelf: [0], transit: [[next, later] as const] },
    holdCost: 2,
    lostSaleCost: 10,
  });
  const most = 1_000_000_000;
  expect(() => createShop(setup(most, most))).not.toThrow();
  expect(() => createShop(setup(most + 1, 0))).toThrow("transit");
  expect(() => createShop(setup(0, -1))).toThrow("transit");
  expect(() => createShop(setup(0, 0.5))).toThrow("transit");
  expect(() => createShop(setup(0, 0)).step([most + 1])).toThrow("order");
});

test("an unknown cost of a lost sale is refused", () => {
  expect(() => createGame(shop, demand, 7)).toThrow("lost sale");
});
