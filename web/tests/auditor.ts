/**
 * Checks what the page says at the end against numbers worked out another way: from the shop by hand,
 * from the planners' ledgers and from a planner that reads the finished record cut back to each week.
 * A sentence that isn't on the list below is a problem too: nobody would check it.
 */
import type { DemandData, ShopData } from "../src/engine/game";
import type { ShopLog } from "../src/engine/log";
import { newPlanner, planOrder } from "../src/engine/planner";
import { playAll } from "./play";
import { byHand } from "./ways";

export type Who = "you" | "none" | "floor" | "all-sales";
export const PEOPLE: Record<Who, string> = {
  you: "You",
  none: "Planner that believes its record",
  floor: "Planner that corrects sold-out weeks",
  "all-sales": "Planner shown everything",
};

export interface Facts {
  wanted: number;
  sold: number;
  missed: number;
  /** Weeks that ended with an empty shelf, and those of them in which somebody wanted more. */
  empty: number;
  hid: number;
  /** Each forecast for three weeks, and what came in them. Dark ones have a week that ended empty. */
  forecasts: { forecast: number; sold: number; wanted: number; dark: boolean }[];
  /** Packs that a forecast was off, on average: by what was sold, and by what was wanted. */
  reported: number;
  real: number;
  /** By the price of a missed sale in tenths of a euro. All amounts are in tenths too. */
  costs: Record<number, Record<Who, { left: number; missed: number; all: number }>>;
}

const sum = (list: readonly number[]) => list.reduce((a, b) => a + b, 0);

/** The log as it was before week `week` was played. */
function cutBack(log: ShopLog, week: number): ShopLog {
  const past = <T>(part: readonly (readonly T[])[], more = 0) =>
    part.map((row) => row.slice(0, log.since + week + more));
  return {
    rows: log.rows,
    firstWeek: log.firstWeek,
    since: log.since,
    sold: past(log.sold),
    endedEmpty: past(log.endedEmpty),
    notObserved: past(log.notObserved),
    nothingToSell: past(log.nothingToSell),
    ordered: past(log.ordered),
    shelf: past(log.shelf, 1),
    transit: past(log.transit, 1),
  };
}

export function facts(shop: ShopData, demand: DemandData, row: number, orders: number[]): Facts {
  const weeks = byHand(shop, demand, row, orders);
  // The opening stock has the past average of each product on its way.
  const all = shop.rows.map((_, i) =>
    weeks.map((_, week) => (i === row ? (orders[week] ?? 0) : shop.opening.transit[i]![0]!)),
  );
  const { lostSaleCosts, holdCost, startLevel, window } = shop.settings;

  const costs: Facts["costs"] = {};
  for (const price of lostSaleCosts) {
    const { visitor, planners } = playAll(shop, demand, price, all);
    const paid = ({ ledger }: typeof visitor) => ({
      left: holdCost * sum(ledger.left[row]!),
      missed: price * sum(ledger.lost[row]!),
      all: sum(ledger.cost[row]!),
    });
    costs[price] = {
      you: paid(visitor),
      none: paid(planners.none),
      floor: paid(planners.floor),
      "all-sales": paid(planners["all-sales"]),
    };
  }

  const { log } = playAll(shop, demand, lostSaleCosts[0]!, all).visitor;
  let reader = newPlanner("none", { window, startLevel, target: 0.5 });
  const forecasts = weeks.slice(2).map((_, week) => {
    reader = planOrder(reader, cutBack(log, week)).planner;
    const three = weeks.slice(week, week + 3);
    return {
      forecast: reader.issued[week]![row]!,
      sold: sum(three.map(({ sold }) => sold)),
      wanted: sum(three.map(({ wanted }) => wanted)),
      dark: three.some(({ left }) => left === 0),
    };
  });
  const off = (by: "sold" | "wanted") =>
    sum(forecasts.map((one) => Math.abs(one.forecast - one[by]))) / forecasts.length;

  const empty = weeks.filter(({ left }) => left === 0);
  return {
    wanted: sum(weeks.map(({ wanted }) => wanted)),
    sold: sum(weeks.map(({ sold }) => sold)),
    missed: sum(weeks.map(({ missed }) => missed)),
    empty: empty.length,
    hid: empty.filter(({ missed }) => missed > 0).length,
    forecasts,
    reported: off("sold"),
    real: off("wanted"),
    costs,
  };
}

const WORDS = "no one two three four five six seven eight nine ten eleven twelve".split(" ");
const count = (word: string) => (WORDS.includes(word) ? WORDS.indexOf(word) : Number(word));
const often = (word: string) =>
  word === "once" ? 1 : word === "twice" ? 2 : count(word.replace(/ times$/, ""));
const tenths = (euros: string) => Math.round(Number(euros) * 10);
const OFTEN = "(once|twice|\\S+ times)";

/** Under 3% apart, the page says that it hardly matters. */
const close = (none: number, all: number) => none === all || Math.abs(none - all) / all < 0.03;

type Check = [RegExp, (found: string[], facts: Facts) => boolean];

const OUTCOME: Check[] = [
  [/^People wanted (\d+)\.$/, ([w], f) => +w! === f.wanted && f.missed > 0],
  [/^You sold (\d+)\.$/, ([s], f) => +s! === f.sold && f.missed > 0],
  [/^People wanted (\d+), and you sold them all\.$/, ([w], f) => +w! === f.sold && !f.missed],
  [/^The (\d+) missed sales are in no record\.$/, ([m], f) => +m! === f.missed && f.missed > 1],
  [/^The one missed sale is in no record\.$/, (_, f) => f.missed === 1],
  [RegExp(`^The shelf ended empty ${OFTEN}\\.$`), ([n], f) => often(n!) === f.empty && f.empty > 0],
  [
    RegExp(`^The shelf ended empty ${OFTEN}, and nobody wanted more\\.$`),
    ([n], f) => often(n!) === f.empty && f.empty > 0 && f.missed === 0,
  ],
  [/^Your record can’t tell you that\.$/, (_, f) => f.empty > 0 && f.missed === 0],
  [/^Each time somebody wanted more\.$/, (_, f) => f.empty > 1 && f.hid === f.empty],
  [
    /^In (\S+) of those weeks somebody wanted more\.$/,
    ([n], f) => count(n!) === f.hid && f.hid > 0 && f.hid < f.empty,
  ],
  [/^The shelf never ended empty, so your record hid nothing\.$/, (_, f) => f.empty === 0],
  [/^The price of that is the stock left over\.$/, (_, f) => f.empty === 0 && f.missed === 0],
  [/^And (\d+) is only what the real shop sold\.$/, ([w], f) => +w! === f.wanted],
  [
    /^Its own shelf may have been empty too, so even this number can be too low\.$/,
    // The published files can't tell: a week with some sales is never marked as sold out.
    () => true,
  ],
];

/** What must not be left out, and when. */
const NEEDED: [RegExp, (facts: Facts) => boolean][] = [
  [/People wanted \d+/, () => true],
  [/You sold \d+\./, (f) => f.missed > 0],
  [/missed sales? (is|are) in no record\./, (f) => f.missed > 0],
  [/The shelf ended empty /, (f) => f.empty > 0],
  [/Your record can’t tell you that\./, (f) => f.empty > 0 && f.missed === 0],
  [/ is only what the real shop sold\. Its own shelf may have been empty too/, () => true],
];

const VERDICT: Check[] = [
  [
    /^The report shows only the smaller number\.$/,
    (_, f) => +f.reported.toFixed(1) < +f.real.toFixed(1),
  ],
  [
    /^The report shows only the larger number\.$/,
    (_, f) => +f.reported.toFixed(1) > +f.real.toFixed(1),
  ],
  [
    /^Nobody in the shop can see the other one\.$/,
    (_, f) => f.reported.toFixed(1) !== f.real.toFixed(1),
  ],
  [
    /^Both are the same, because your record hid nothing\.$/,
    (_, f) => f.missed === 0 && f.reported.toFixed(1) === f.real.toFixed(1),
  ],
  [
    /^Both come out the same here, although your record hid (\d+) missed sales?\.$/,
    ([m], f) => +m! === f.missed && f.missed > 0 && f.reported.toFixed(1) === f.real.toFixed(1),
  ],
];

const ANSWER = (price: number): Check[] => [
  [
    /^Here it hardly matters: the planner that believes its record paid about as much as the one shown everything\.$/,
    (_, { costs }) => close(costs[price]!.none.all, costs[price]!["all-sales"].all),
  ],
  [
    /^Believing the record cost €(\d+\.\d\d) more than being shown everything\.$/,
    ([more], { costs }) => {
      const { none, "all-sales": all } = costs[price]!;
      return tenths(more!) === none.all - all.all && none.all > all.all && !close(none.all, all.all);
    },
  ],
  [
    /^Believing the record even cost €(\d+\.\d\d) less than being shown everything\.$/,
    ([less], { costs }) => {
      const { none, "all-sales": all } = costs[price]!;
      return tenths(less!) === all.all - none.all && none.all < all.all && !close(none.all, all.all);
    },
  ],
];

/** Everything that depends on the game, as the page shows it at the end. */
export interface Shown {
  /** Title and the text right below it. */
  outcome: string;
  reported: string;
  real: string;
  verdict: string;
  /** For each price of a missed sale, in tenths of a euro. */
  prices: Record<number, { answer: string; bars: { who: string; cost: string; parts: string }[] }>;
}

const sentences = (text: string) =>
  text
    .replace(/\s+/g, " ")
    .trim()
    .split(/(?<=\.) (?=\S)/);

/** One line for each thing on the page that isn't true. */
export function audit(shown: Shown, f: Facts): string[] {
  const problems: string[] = [];
  const judge = (text: string, checks: Check[]) => {
    for (const sentence of sentences(text)) {
      const check = checks.find(([pattern]) => pattern.test(sentence));
      if (!check) problems.push(`nobody checks: ${sentence}`);
      else if (!check[1](sentence.match(check[0])!.slice(1), f)) problems.push(`false: ${sentence}`);
    }
  };
  const same = (what: string, found: string, right: string) => {
    if (found !== right) problems.push(`${what}: ${found} instead of ${right}`);
  };

  judge(shown.outcome, OUTCOME);
  for (const [pattern, needed] of NEEDED) {
    if (needed(f) && !pattern.test(shown.outcome.replace(/\s+/g, " "))) {
      problems.push(`left out: ${pattern.source}`);
    }
  }
  same("reported error", shown.reported, f.reported.toFixed(1));
  same("real error", shown.real, f.real.toFixed(1));
  judge(shown.verdict, VERDICT);
  same("prices", Object.keys(shown.prices).join(), Object.keys(f.costs).join());
  for (const [price, { answer, bars }] of Object.entries(shown.prices)) {
    const costs = f.costs[+price]!;
    judge(answer, ANSWER(+price));
    same("bars", bars.map(({ who }) => who).join(), Object.values(PEOPLE).join());
    (Object.keys(PEOPLE) as Who[]).forEach((who, i) => {
      const { left, missed, all } = costs[who];
      const euro = (amount: number) => `€${(amount / 10).toFixed(2)}`;
      same(`${who} at ${price}`, bars[i]!.cost, euro(all));
      const parts = `${euro(left)} for stock left over, ${euro(missed)} for missed sales`;
      same(`${who} at ${price}, parts`, bars[i]!.parts, parts);
      if (left + missed !== all) problems.push(`${who} at ${price}: the parts don't add up`);
    });
  }
  return problems;
}
