/** Every sentence and number of the end, for every product, price and way to play. */
import { expect, test } from "@playwright/test";

import { createHalfYear } from "../src/page/halfyear";
import type { Bill, Ending, ShelfLog } from "../src/page/messages";
import {
  answer,
  before,
  bills,
  everywhere,
  outcome,
  plain,
  seasonal,
  verdict,
  week,
  won,
} from "../src/page/words";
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
          won: won(ending, price, holdCost),
          everywhere: ((all) => ({
            ...all,
            rows: all.rows.map(({ name, cost }) => ({ who: name, cost })),
          }))(everywhere(ending, price, holdCost)),
          season: seasonal(ending, price, holdCost),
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
  const three = { none, floor: none, "all-sales": none };
  const ending: Ending = {
    wanted: weeks.map(([, wanted]) => wanted),
    forecast: weeks.map((_, i) => forecast[i] ?? 0),
    bills: { you: none, ...three },
    withoutSeason: three,
    opened: { shelves: 7, sameOrder: { left: 1, missed: 0 }, planners: three, withoutSeason: three },
    shelves: [],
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
    "Here it hardly matters: the planner that believes its record paid about as much as the one that " +
    "also sees missed sales.";
  expect(say({ left: 20, missed: 6 }, { left: 30, missed: 1 })).toBe(
    "Believing the record cost €3.00 more than also seeing the missed sales.",
  );
  expect(say({ left: 30, missed: 1 }, { left: 20, missed: 6 })).toBe(
    "Believing the record even cost €3.00 less than also seeing the missed sales.",
  );
  // The same to the cent, though not for the same things.
  const same =
    "Here it makes no difference: the planner that believes its record paid exactly as much as the one " +
    "that also sees missed sales.";
  expect(say({ left: 5, missed: 10 }, { left: 10, missed: 9 })).toBe(same);
  expect(say({ left: 0, missed: 0 }, { left: 0, missed: 0 })).toBe(same);
  expect(say({ left: 1, missed: 0 }, { left: 0, missed: 0 })).toContain("€0.20 more");
  // It matters from 3% on.
  expect(say({ left: 102, missed: 0 }, { left: 100, missed: 0 })).toBe(hardly);
  expect(say({ left: 103, missed: 0 }, { left: 100, missed: 0 })).toContain("€0.60 more");
  expect(say({ left: 0, missed: 0 }, { left: 1, missed: 0 })).toContain("€0.20 less");
});

/** Bills of so many units left over, for prices at which one of them costs a euro. */
const euros = (none: number, floor: number, all: number) => ({
  none: { left: none, missed: 0 },
  floor: { left: floor, missed: 0 },
  "all-sales": { left: all, missed: 0 },
});

test("whoever paid less than all three planners is told so, and nobody else", () => {
  const { ending } = made([[1, 1]]);
  const say = (you: Bill, price = 10) => {
    ending.bills = { ...euros(30, 31, 35), you };
    return won(ending, price, 10);
  };
  const less = "You paid less than all three planners.";
  expect(say({ left: 29, missed: 0 })).toBe(less);
  expect(say({ left: 30, missed: 0 })).toBe(""); // as much as one of them
  expect(say({ left: 33, missed: 0 })).toBe(""); // less than one of them
  expect(say({ left: 40, missed: 0 })).toBe("");
  // It can hold at one price and not at another.
  expect(say({ left: 25, missed: 5 })).toBe("");
  expect(say({ left: 25, missed: 5 }, 4)).toBe(less);
});

test("what all shelves together say, whoever paid less on them", () => {
  const { ending } = made([[1, 1]]);
  const say = (same: number, planners: [number, number, number]) => {
    ending.opened = { ...ending.opened, sameOrder: { left: same, missed: 0 }, planners: euros(...planners) };
    return everywhere(ending, 10, 10);
  };
  const { title, rows, text } = say(33_593, [27_032, 26_912, 26_811]);
  expect(title).toBe("All 7 shelves that opened that morning");
  expect(rows.map(({ name, cost }) => `${name}: ${cost}`)).toEqual([
    "The same order every week: €33,593",
    "Planner that believes its record: €27,032",
    "Planner that corrects sold-out weeks: €26,912",
    "Planner that also sees missed sales: €26,811",
  ]);
  expect(text).toBe(
    "One shelf can be luck. Over all of them, the planners paid 20% less than the same order every " +
      "week. What the record hides hardly mattered: believing the record cost 0.8% more than also " +
      "seeing the missed sales.",
  );
  expect(rows[0]!.about).toBe("each shelf its own past average, as the button proposes");
  expect(say(1_234_567, [950, 950, 950]).rows.map(({ cost }) => cost)).toEqual(
    ["€1,234,567", "€950", "€950", "€950"],
  );
  // Whole euros, rounded.
  ending.opened.sameOrder = { left: 0, missed: 268_106 };
  expect(everywhere(ending, 1, 10).rows[0]!.cost).toBe("€26,811");

  const planners = (...found: [number, number, number]) =>
    say(1000, found).text.match(/Over all of them, (.+?)\./)![1];
  const than = (way: string) => `the planners paid ${way} the same order every week`;
  expect(planners(800, 800, 800)).toBe(than("20% less than"));
  expect(planners(800, 850, 810)).toBe(than("15% to 20% less than"));
  expect(planners(1200, 1200, 1200)).toBe(than("20% more than"));
  expect(planners(1070, 1010, 1020)).toBe(than("1% to 7% more than"));
  expect(planners(950, 1000, 1030)).toBe(than("between 5% less and 3% more than"));
  expect(planners(1001, 999, 1000)).toBe(than("about as much as"));

  const hides = (none: number, all: number) =>
    say(100_000, [none, 90_000, all]).text.match(/What the record hides .+$/)![0];
  const seeing = "also seeing the missed sales.";
  expect(hides(102_900, 100_000)).toBe(
    `What the record hides hardly mattered: believing the record cost 2.9% more than ${seeing}`,
  );
  expect(hides(99_500, 100_000)).toBe(
    `What the record hides hardly mattered: believing the record even cost 0.5% less than ${seeing}`,
  );
  expect(hides(103_000, 100_000)).toBe(
    `What the record hides mattered: believing the record cost 3.0% more than ${seeing}`,
  );
  expect(hides(80_000, 100_000)).toBe(
    `What the record hides mattered: believing the record even cost 20.0% less than ${seeing}`,
  );
  for (const none of [100_000, 100_040, 99_960]) {
    expect(hides(none, 100_000)).toBe(
      `What the record hides hardly mattered: believing the record cost about as much as ${seeing}`,
    );
  }
});

test("what last year's season did to the planners is counted, here and on all shelves", () => {
  const { ending } = made([[1, 1]]);
  /** Of the three, so many paid more with the season than without it, and the first other one as much. */
  const say = (here: number, all: number) => {
    const paid = (more: number) => euros(...([0, 1, 2].map((i) => (i < more ? 9 : i === more ? 8 : 7)) as [number, number, number]));
    ending.bills = { ...ending.bills, ...paid(here) };
    ending.withoutSeason = euros(8, 8, 8);
    ending.opened = { ...ending.opened, planners: paid(all), withoutSeason: euros(8, 8, 8) };
    return seasonal(ending, 10, 10);
  };
  expect(say(3, 3)).toBe(
    "This half year that cost all three of them more than expecting no season, here and over all 7 shelves.",
  );
  expect(say(0, 0)).toBe(
    "This half year that cost none of them more than expecting no season, here and over all 7 shelves.",
  );
  expect(say(1, 3)).toBe(
    "Over all 7 shelves, that cost all three of them more this half year than expecting no season. " +
      "Here it cost one of them more.",
  );
  expect(say(2, 0)).toBe(
    "Over all 7 shelves, that cost none of them more this half year than expecting no season. " +
      "Here it cost two of them more.",
  );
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
  // All 13 weeks count, also the oldest one.
  expect(before({ ...log, before: [25, ...Array<number>(12).fill(12)] })).toBe(
    "In the 13 weeks before you, it sold about 13 a week, never more than 25.",
  );
  // For each product, from the file.
  shop.rows.forEach((product, row) => {
    const weeks = shop.history.sold[row]!.slice(-13);
    const mean = weeks.reduce((a, b) => a + b, 0) / 13;
    const usual = mean < 1 ? "less than one" : `about ${Math.round(mean)}`;
    expect(before(createHalfYear(shop, demand, study, product).log()), product).toBe(
      `In the 13 weeks before you, it sold ${usual} a week, never more than ${Math.max(...weeks)}.`,
    );
  });
});

test("the four who paid have the names that the checks expect", () => {
  const { ending } = made([[1, 1]]);
  const four = bills(ending, 10, 2);
  expect(four.map(({ name }) => name)).toEqual(
    (["you", "none", "floor", "all-sales"] satisfies Who[]).map((who) => PEOPLE[who]),
  );
  // It doesn't know the future, and it still knows more than any shop.
  expect(four[3]!.about).toBe("week by week, afterwards; no shop can");
});
