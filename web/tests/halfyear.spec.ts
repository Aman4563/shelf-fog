/** What the worker holds: one visitor's half year. Until it is over, it gives out log fields only. */
import { expect, test } from "@playwright/test";

import { judged, meanError } from "../src/page/account";
import { createHalfYear } from "../src/page/halfyear";
import { bundledDemand, bundledShop, game12, pageGames, VIEWS } from "./data";
import { byHand, WAYS } from "./ways";

const shop = bundledShop();
const demand = bundledDemand();
const sum = (list: readonly number[]) => list.reduce((a, b) => a + b, 0);
const all26 = (orders: number[]) => [...orders, 0, 0];

test("each product's half year equals Python's, to the last bit of every forecast", () => {
  const games = pageGames();
  expect(games.map((game) => game.product)).toEqual(shop.rows);
  for (const game of games) {
    const half = createHalfYear(shop, demand, game.product);
    for (const units of game.orders) half.play(units);
    expect(half.log().sold).toEqual(game.sold);
    const { forecast, bills } = half.ending();
    expect(forecast).toEqual(game.forecast);
    for (const { you } of bills) expect(you).toEqual({ left: game.left, missed: game.missed });
  }
});

test("the forecast's error is what the study's own function measures", () => {
  for (const game of pageGames()) {
    const half = createHalfYear(shop, demand, game.product);
    for (const units of game.orders) half.play(units);
    const forecasts = judged(half.log(), half.ending());
    expect(forecasts).toHaveLength(game.forecasts);
    const [bySales, byDemand] = [meanError(forecasts, "sold"), meanError(forecasts, "wanted")];
    expect(bySales).toBeCloseTo(game.errorBySales / game.forecasts, 10);
    expect(byDemand).toBeCloseTo(game.errorByDemand / game.forecasts, 10);
  }
});

test("the planners' bills are those of Python's planners, at each price of a missed sale", () => {
  shop.rows.forEach((product, row) => {
    const half = createHalfYear(shop, demand, product);
    while (!half.over) half.play(1);
    const { bills } = half.ending();
    expect(bills.map((bill) => bill.lostSale)).toEqual(game12().map((game) => game.lost));
    game12().forEach(({ planners }, i) => {
      for (const view of ["none", "floor", "all-sales"] as const) {
        const { left, lost } = planners[view].ledger;
        expect(bills[i]![view]).toEqual({ left: sum(left[row]!), missed: sum(lost[row]!) });
      }
    });
  });
});

test("the planners order more here than among the study's 599 shelves, and the season is why", () => {
  const [most, ...others] = shop.history.sold.map(sum).sort((a, b) => b - a);
  expect(most).toBeGreaterThan(sum(others));
  const opening = shop.rows.indexOf("4-124");
  for (const { lost, planners, amongAll } of game12()) {
    for (const view of VIEWS) {
      const [here, there] = [planners[view], amongAll[view]];
      // The rows of a shop share the season and the level, and nothing else. The level is the same.
      expect(here.level).toEqual(there.level);
      here.log.ordered.map(sum).forEach((units, row) => {
        const what = `${shop.rows[row]}, ${view}, lost sale at ${lost}`;
        expect(units, what).toBeGreaterThan(there.units[row]!);
      });
      // "On 4-124 they pay about three times as much", says docs/method.md.
      expect(Math.round(sum(here.ledger.cost[opening]!) / there.cost[opening]!)).toBe(3);
    }
  }
});

test("the planners order the same at every price, as the page says", () => {
  const [first, ...others] = game12();
  expect(others).toHaveLength(2);
  for (const view of VIEWS) {
    const { log, level } = first!.planners[view];
    for (const { planners } of others) expect(planners[view].log.ordered).toEqual(log.ordered);
    // Because the level goes down whenever it is looked at, each fourth week, says docs/method.md.
    const looks = level.filter((_, week) => week % 4 === 0);
    expect(looks).toEqual([...looks].sort((a, b) => b - a));
    expect(new Set(looks).size).toBe(7);
  }
});

test("the log holds one product's own record, week by week", () => {
  const half = createHalfYear(shop, demand, "61-39");
  const row = shop.rows.indexOf("61-39");
  const opened = half.log();
  expect(opened).toEqual({
    product: "61-39",
    weeks: 26,
    before: shop.history.sold[row]!.slice(-13),
    sold: [],
    endedEmpty: [],
    nothingToSell: [],
    ordered: [],
    shelf: [shop.opening.shelf[row]],
    transit: [shop.opening.transit[row]],
  });
  half.play(4);
  half.play(0);
  const log = half.log();
  expect(log.ordered).toEqual([4, 0]);
  expect(log.transit.at(-1)).toEqual([4, 0]);
  expect(log.shelf).toHaveLength(3);
  expect(log.sold).toHaveLength(2);
  log.sold.forEach((sold, week) => {
    const start = log.shelf[week]! + log.transit[week]![0];
    expect(log.shelf[week + 1]).toBe(start - sold);
    expect(log.endedEmpty[week]).toBe(sold === start);
    expect(log.nothingToSell[week]).toBe(start === 0);
  });
});

test("before the end nothing can be asked but the log", () => {
  const half = createHalfYear(shop, demand, null);
  while (!half.over) {
    expect(Object.keys(half).sort()).toEqual(["ending", "log", "over", "play"]);
    expect(() => half.ending()).toThrow("isn't over");
    expect(half.play(12)).toBeUndefined();
  }
  expect(half.ending().wanted).toEqual(demand.wanted[shop.rows.indexOf("4-124")]);
  expect(() => half.play(12)).toThrow("over");
});

test("40 more people behind an empty shelf change nothing before the end", () => {
  let changed = 0;
  for (const [row, product] of shop.rows.entries()) {
    for (const way of ["nothing ordered", "the past average", "by chance"]) {
      const orders = all26(WAYS[way]!(shop, row));
      const more = structuredClone(demand);
      // Where the shelf is bare the next morning. Not by the log's own mark, which is under test.
      byHand(shop, demand, row, orders).forEach(({ left }, week) => {
        if (left > 0) return;
        more.wanted[row]![week]! += 40;
        changed++;
      });
      const [a, b] = [createHalfYear(shop, demand, product), createHalfYear(shop, more, product)];
      for (const units of orders) {
        expect(b.log()).toEqual(a.log());
        a.play(units);
        b.play(units);
      }
      expect(b.log()).toEqual(a.log());
    }
  }
  expect(changed).toBeGreaterThan(300);
});

test("without a product, or with one that isn't there, the usual one opens", () => {
  for (const product of [null, "", "9-999"]) {
    expect(createHalfYear(shop, demand, product).log().product).toBe("4-124");
  }
  expect(createHalfYear(shop, demand, "60-23").log().product).toBe("60-23");
});
