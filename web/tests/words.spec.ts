/** Every sentence and number of the end, for every product, price and way to play. */
import { expect, test } from "@playwright/test";

import { createHalfYear } from "../src/page/halfyear";
import type { Bill, Ending, ShelfLog } from "../src/page/messages";
import { answer, before, bills, outcome, plain, verdict, week } from "../src/page/words";
import { audit, facts, PEOPLE, type Shown, type Who } from "./auditor";
import { bundledDemand, bundledShop, bundledStudy } from "./data";
import { WAYS } from "./ways";

const shop = bundledShop();
const demand = bundledDemand();
const study = bundledStudy();
const PRICES = shop.settings.lostSaleCosts;
const { holdCost } = shop.settings;

/** All the page says, from the functions that the page uses. */
function said(log: ShelfLog, ending: Ending): Shown {
  const { head, tail, limit } = outcome(log, ending);
  const { reported, real, text } = verdict(log, ending);
  return {
    outcome: `${head} ${plain(tail)} ${limit}`,
    reported,
    real,
    verdict: text,
    prices: Object.fromEntries(
      PRICES.map((price) => [
        price,
        {
          answer: answer(ending, price, holdCost),
          bars: bills(ending, price, holdCost).map(({ name, cost, parts }) => ({ who: name, cost, parts })),
        },
      ]),
    ),
  };
}

test("every sentence and number of the end is true", () => {
  test.setTimeout(120_000);
  shop.rows.forEach((product, row) => {
    for (const [name, way] of Object.entries(WAYS)) {
      const orders = way(shop, row);
      const half = createHalfYear(shop, demand, study, product);
      for (const units of [...orders, 0, 0]) half.play(units);
      const problems = audit(said(half.log(), half.ending()), facts(shop, demand, row, orders));
      expect(problems, `${product}, ${name}`).toEqual([]);
    }
  });
});

// ---- small made-up shelves, for every sentence that a half year can end with ----

/** A shelf from `[start, wanted]` for each week. */
function made(weeks: [number, number][], forecast: number[] = []) {
  const sold = weeks.map(([start, wanted]) => Math.min(start, wanted));
  const log: ShelfLog = {
    product: "1-1",
    weeks: weeks.length,
    before: [1],
    sold,
    endedEmpty: weeks.map(([start, wanted]) => wanted >= start),
    nothingToSell: weeks.map(([start]) => start === 0),
    ordered: weeks.map(() => 0),
    shelf: [0, ...weeks.map(([start], i) => start - sold[i]!)],
    transit: weeks.map(() => [0, 0]),
  };
  const none: Bill = { left: 0, missed: 0 };
  const ending: Ending = {
    wanted: weeks.map(([, wanted]) => wanted),
    forecast: weeks.map((_, i) => forecast[i] ?? 0),
    bills: { you: none, none, floor: none, "all-sales": none },
  };
  return { log, ending };
}
const end = (weeks: [number, number][]) => {
  const { log, ending } = made(weeks);
  const { head, tail } = outcome(log, ending);
  return `${head} ${plain(tail)}`.replaceAll("\u00a0", " ");
};

test("the title and what stands below it, whatever happened", () => {
  expect(end([[2, 5], [3, 3], [4, 6]])).toBe(
    "People wanted 14. You sold 9. The 5 missed sales are in no record. " +
      "The shelf ended empty three times. In two of those weeks somebody wanted more.",
  );
  expect(end([[2, 5], [0, 1]])).toBe(
    "People wanted 6. You sold 2. The 4 missed sales are in no record. " +
      "The shelf ended empty twice. Each time somebody wanted more.",
  );
  expect(end([[2, 3], [4, 1]])).toBe(
    "People wanted 4. You sold 3. The one missed sale is in no record. The shelf ended empty once.",
  );
  expect(end([[2, 3], [1, 1]])).toBe(
    "People wanted 4. You sold 3. The one missed sale is in no record. " +
      "The shelf ended empty twice. In one of those weeks somebody wanted more.",
  );
  expect(end([[2, 2], [4, 1]])).toBe(
    "People wanted 3, and you sold them all. " +
      "The shelf ended empty once, and nobody wanted more. Your record can’t tell you that.",
  );
  expect(end([[2, 1], [4, 1]])).toBe(
    "People wanted 2, and you sold them all. " +
      "The shelf never ended empty, so your record hid nothing. The price of that is the stock left over.",
  );
});

test("the two errors are over three weeks together, and the sentence names the smaller one", () => {
  // Sold 1, 1, 1, 4 and wanted 1, 1, 3, 4: three weeks bring 3 and 6, or 5 and 8.
  const weeks: [number, number][] = [[2, 1], [2, 1], [1, 3], [5, 4]];
  const say = (forecast: number[], shelf = weeks) => {
    const { log, ending } = made(shelf, forecast);
    const { reported, real, text } = verdict(log, ending);
    return [reported, real, text];
  };
  const see = "Nobody in the shop can see the other one.";
  expect(say([3, 4])).toEqual(["1.0", "3.0", `The report shows only the smaller number. ${see}`]);
  expect(say([6, 8])).toEqual(["2.5", "0.5", `The report shows only the larger number. ${see}`]);
  expect(say([4, 7])).toEqual([
    "1.0",
    "1.0",
    "Both come out the same here, although your record hid 2 missed sales.",
  ]);
  expect(say([5.5, 8.5], [[2, 1], [2, 1], [3, 4], [5, 4]])).toEqual([
    "0.5",
    "0.5",
    "Both come out the same here, although your record hid 1 missed sale.",
  ]);
  expect(say([3, 4], [[2, 1], [2, 1], [3, 1], [5, 4]])).toEqual([
    "1.0",
    "1.0",
    "Both are the same, because your record hid nothing.",
  ]);
});

test("the answer follows from what the two planners paid", () => {
  const { ending } = made([[1, 1]]);
  const say = (none: Bill, all: Bill) => {
    ending.bills = { ...ending.bills, none, "all-sales": all };
    return answer(ending, 10, 2);
  };
  const hardly =
    "Here it hardly matters: the planner that believes its record paid about as much as the one shown everything.";
  expect(say({ left: 20, missed: 6 }, { left: 30, missed: 1 })).toBe(
    "Believing the record cost €3.00 more than being shown everything.",
  );
  expect(say({ left: 30, missed: 1 }, { left: 20, missed: 6 })).toBe(
    "Believing the record even cost €3.00 less than being shown everything.",
  );
  // The same to the cent, though not for the same things.
  const same =
    "Here it makes no difference: the planner that believes its record paid exactly as much as the one shown everything.";
  expect(say({ left: 5, missed: 10 }, { left: 10, missed: 9 })).toBe(same);
  expect(say({ left: 0, missed: 0 }, { left: 0, missed: 0 })).toBe(same);
  expect(say({ left: 1, missed: 0 }, { left: 0, missed: 0 })).toContain("€0.20 more");
  // It matters from 3% on.
  expect(say({ left: 102, missed: 0 }, { left: 100, missed: 0 })).toBe(hardly);
  expect(say({ left: 103, missed: 0 }, { left: 100, missed: 0 })).toContain("€0.60 more");
  expect(say({ left: 0, missed: 0 }, { left: 1, missed: 0 })).toContain("€0.20 less");
});

test("what is said of a week, before and after the fog", () => {
  const { log, ending } = made([[9, 3], [7, 9], [0, 4], [5, 5]]);
  const say = (t: number, end?: Ending) => plain(week(log, t, end)).replaceAll("\u00a0", " ");
  expect([0, 1, 2, 3].map((t) => say(t))).toEqual([
    "Week 1: 3 sold, 6 left over.",
    "Week 2: 7 sold, then the shelf was empty. At least 7 wanted.",
    "Week 3: nothing to sell, so nobody knows what was wanted.",
    "Week 4: 5 sold, then the shelf was empty. At least 5 wanted.",
  ]);
  expect([0, 1, 2, 3].map((t) => say(t, ending))).toEqual([
    "Week 1: people wanted 3. 3 sold, 6 left over.",
    "Week 2: people wanted 9. 7 sold, 2 missed.",
    "Week 3: people wanted 4. 0 sold, 4 missed.",
    "Week 4: people wanted 5. 5 sold, 0 left over.",
  ]);
});

test("what the shelf sold before the visitor came", () => {
  const { log } = made([[1, 1]]);
  expect(before({ ...log, before: [12, 13, 20, 5] })).toBe(
    "In the 13 weeks before you, it sold about 13 a week, never more than 20.",
  );
  expect(before({ ...log, before: [0, 0, 1, 1] })).toBe(
    "In the 13 weeks before you, it sold less than one a week, never more than 1.",
  );
});

test("the four who paid have the names that the checks expect", () => {
  const { ending } = made([[1, 1]]);
  expect(bills(ending, 10, 2).map(({ name }) => name)).toEqual(
    (["you", "none", "floor", "all-sales"] satisfies Who[]).map((who) => PEOPLE[who]),
  );
});
