/** What the worker holds: one visitor's half year. Until it is over, it gives out log fields only. */
import { expect, test } from "@playwright/test";

import { createGame } from "../src/engine/game";
import { judged, meanError, upTo } from "../src/page/account";
import { createHalfYear } from "../src/page/halfyear";
import { oneShelf } from "../src/page/products";
import { learned } from "../src/page/study";
import { bundledDemand, bundledShop, bundledStudy, game12, pageGames, VIEWS } from "./data";
import { logged } from "./play";
import { byHand, WAYS } from "./ways";

const shop = bundledShop();
const demand = bundledDemand();
const study = bundledStudy();
const sum = (list: readonly number[]) => list.reduce((a, b) => a + b, 0);
const all26 = (orders: number[]) => [...orders, 0, 0];

test("each planner does for its one shelf what it does among all 599, at each price", () => {
  const games = game12();
  expect(games.map(({ lost }) => lost)).toEqual(shop.settings.lostSaleCosts);
  for (const { lost, amongAll } of games) {
    shop.rows.forEach((product, row) => {
      const game = createGame(...oneShelf(shop, demand, row), lost, learned(shop, study));
      while (!game.over) game.order([1]);
      const { planners } = game.result();
      for (const view of VIEWS) {
        const [here, there] = [planners[view], amongAll[view]];
        const what = `${product}, ${view}, lost sale at ${lost}`;
        expect(here.forecast, `${what}: forecast, to the last bit`).toEqual([there.forecast[row]]);
        expect(here.level, `${what}: level`).toEqual(there.level);
        for (const [part, mine] of Object.entries(logged(here.log))) {
          expect(mine, `${what}: ${part}`).toEqual([there.log[part as keyof typeof there.log][row]]);
        }
        for (const part of ["left", "lost", "cost"] as const) {
          expect(here.ledger[part], `${what}: ${part}`).toEqual([there.ledger[part][row]]);
        }
      }
    });
  }
});

test("each morning's season is the one that the study's planner had, to the last bit", () => {
  const found = learned(shop, study);
  for (const { amongAll } of game12()) {
    for (const view of VIEWS) expect(found[view].seasons, view).toEqual(amongAll[view].season);
  }
});

test("each product's half year equals Python's, to the last bit of every forecast", () => {
  const games = pageGames();
  expect(games.map((game) => game.product)).toEqual(shop.rows);
  for (const game of games) {
    const half = createHalfYear(shop, demand, study, game.product);
    for (const units of game.orders) half.play(units);
    expect(half.log().sold).toEqual(game.sold);
    const { forecast, bills } = half.ending();
    expect(forecast).toEqual(game.forecast);
    expect(bills.you).toEqual({ left: game.left, missed: game.missed });
  }
});

test("the forecast's error is what the study's own function measures", () => {
  for (const game of pageGames()) {
    const half = createHalfYear(shop, demand, study, game.product);
    for (const units of game.orders) half.play(units);
    const forecasts = judged(half.log(), half.ending());
    expect(forecasts).toHaveLength(game.forecasts);
    const [bySales, byDemand] = [meanError(forecasts, "sold"), meanError(forecasts, "wanted")];
    expect(bySales).toBeCloseTo(game.errorBySales / game.forecasts, 10);
    expect(byDemand).toBeCloseTo(game.errorByDemand / game.forecasts, 10);
  }
});

test("the planners' bills are those of Python's planners among all 599, at each price", () => {
  const games = game12();
  shop.rows.forEach((product, row) => {
    const half = createHalfYear(shop, demand, study, product);
    while (!half.over) half.play(1);
    const { bills } = half.ending();
    for (const { lost: price, amongAll } of games) {
      for (const view of VIEWS) {
        const { left, lost } = amongAll[view].ledger;
        const theirs = { left: sum(left[row]!), missed: sum(lost[row]!) };
        expect(bills[view], `${product}, ${view}, lost sale at ${price}`).toEqual(theirs);
      }
    }
  });
});

test("what they would have paid without last year's season is what the engine finds too", () => {
  const known = learned(shop, study);
  const flat = { ...known };
  for (const view of VIEWS) {
    const { levels, seasons } = known[view];
    flat[view] = { levels, seasons: seasons.map((week) => week.map(() => 1)) };
  }
  shop.rows.forEach((product, row) => {
    const game = createGame(...oneShelf(shop, demand, row), 10, flat);
    while (!game.over) game.order([1]);
    const { planners } = game.result();
    const half = createHalfYear(shop, demand, study, product);
    while (!half.over) half.play(1);
    for (const view of VIEWS) {
      const { left, lost } = planners[view].ledger;
      const found = { left: sum(left[0]!), missed: sum(lost[0]!) };
      expect(half.ending().withoutSeason[view], `${product}, ${view}`).toEqual(found);
    }
    expect(half.ending().opened).toEqual(study.opened);
  });
});

test("with the season of 12 products alone they ordered too much, as docs/method.md says", () => {
  const sales = shop.history.sold.map(sum);
  expect((sales[shop.rows.indexOf("60-23")]! / sum(sales)).toFixed(2)).toBe("0.70");
  const opening = shop.rows.indexOf("4-124");
  for (const { lost, planners, amongAll } of game12()) {
    for (const view of VIEWS) {
      const [alone, among] = [planners[view], amongAll[view]];
      // The rows of a shop share the season and the level, and nothing else. The level is the same.
      expect(alone.level).toEqual(among.level);
      alone.log.ordered.forEach((units, row) => {
        const what = `${shop.rows[row]}, ${view}, lost sale at ${lost}`;
        expect(sum(units), what).toBeGreaterThan(sum(among.log.ordered[row]!));
      });
      const paid = [alone, among].map(({ ledger }) => sum(ledger.cost[opening]!));
      expect(Math.round(paid[0]! / paid[1]!)).toBe(3); // "about three times as much"
    }
  }
});

test("the planners order the same at every price, as the page says", () => {
  const [first, ...others] = game12();
  expect(others).toHaveLength(2);
  for (const view of VIEWS) {
    const { log, level } = first!.amongAll[view];
    for (const { amongAll } of others) expect(amongAll[view].log.ordered).toEqual(log.ordered);
    // Because the level goes down whenever it is looked at, each fourth week, says docs/method.md.
    const looks = level.filter((_, week) => week % 4 === 0);
    expect(looks).toEqual([...looks].sort((a, b) => b - a));
    expect(new Set(looks).size).toBe(7);
  }
});

test("one shelf is one shelf: nothing about the other eleven changes anything", () => {
  const row = shop.rows.indexOf("61-39");
  const others = <T>(rows: readonly T[], change: (one: T) => T): T[] =>
    rows.map((one, i) => (i === row ? one : change(one)));
  const more = (weeks: readonly number[]) => weeks.map((units, week) => 3 * units + (week % 5));
  const { history, opening } = shop;
  const other = {
    ...shop,
    history: { ...history, sold: others(history.sold, more) },
    opening: {
      shelf: others(opening.shelf, (units) => units + 7),
      transit: others(opening.transit, more),
    },
  };
  const a = createHalfYear(shop, demand, study, "61-39");
  const b = createHalfYear(other, { wanted: others(demand.wanted, more) }, study, "61-39");
  for (const units of all26(WAYS["by chance"]!(shop, row))) {
    expect(b.log()).toEqual(a.log());
    a.play(units);
    b.play(units);
  }
  // At the end all twelve can be chosen, each with its own past. Everything else is this shelf's.
  const [end, same] = [a.ending(), b.ending()];
  expect({ ...same, shelves: null }).toEqual({ ...end, shelves: null });
});

test("the log up to a week is the log that the shop had then", () => {
  const half = createHalfYear(shop, demand, study, "4-124");
  const logs = [half.log()];
  for (const units of all26(WAYS["by chance"]!(shop, 0))) {
    half.play(units);
    logs.push(half.log());
  }
  logs.forEach((log, weeks) => expect(upTo(half.log(), weeks), `week ${weeks}`).toEqual(log));
});

test("the log holds one product's own record, week by week", () => {
  const half = createHalfYear(shop, demand, study, "61-39");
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
  const half = createHalfYear(shop, demand, study, null);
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
      const a = createHalfYear(shop, demand, study, product);
      const b = createHalfYear(shop, more, study, product);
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

test("without a product, or with one that isn't there, the one of the rule opens", () => {
  // With the past of these two swapped, the rule picks the other one, and it isn't the first here.
  const [usual, other] = [shop.rows.indexOf("4-124"), shop.rows.indexOf("61-39")];
  const sold = shop.history.sold.map((weeks, row, all) =>
    row === usual ? all[other]! : row === other ? all[usual]! : weeks,
  );
  const swapped = { ...shop, history: { ...shop.history, sold } };
  for (const product of [null, "", "9-999"]) {
    expect(createHalfYear(shop, demand, study, product).log().product).toBe("4-124");
    expect(createHalfYear(swapped, demand, study, product).log().product).toBe("61-39");
  }
  expect(createHalfYear(shop, demand, study, "60-23").log().product).toBe("60-23");
});
