/**
 * Checks what the page says at the end against numbers worked out another way: the visitor's shelf and
 * their forecasts by hand, and the planners' bills from Python's planners among all 599 shelves. The
 * units summed over many shelves are the data file's, which Python's tests hold to the study.
 * A sentence that isn't on the list below is a problem too: nobody would check it.
 */
import type { DemandData, ShopData } from "../src/engine/game";
import type { Bill } from "../src/page/messages";
import { bundledStudy, game12, VIEWS, type View } from "./data";
import { byHand, forecastByHand } from "./ways";

export type Who = "you" | "none" | "floor" | "all-sales";
export const PEOPLE: Record<Who, string> = {
  you: "You",
  none: "Planner that believes its record",
  floor: "Planner that corrects sold-out weeks",
  "all-sales": "Planner that also sees missed sales",
};
const SAME = "The same order every week";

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
  /** How many shelves opened on the first morning, and what each way to order cost on all of them. */
  shelves: number;
  everywhere: Record<number, { same: number; none: number; floor: number; "all-sales": number }>;
  /** Of the three planners, those that paid more than they would have without last year's season. */
  misled: Record<number, { here: number; everywhere: number }>;
}

const sum = (list: readonly number[]) => list.reduce((a, b) => a + b, 0);

const games = game12();
const study = bundledStudy();

export function facts(shop: ShopData, demand: DemandData, row: number, orders: number[]): Facts {
  const weeks = byHand(shop, demand, row, orders);
  const { holdCost } = shop.settings;

  const costs: Facts["costs"] = {};
  const everywhere: Facts["everywhere"] = {};
  const misled: Facts["misled"] = {};
  const { opened, withoutSeason } = study;
  for (const { lost: price, amongAll } of games) {
    const [left, missed] = [
      holdCost * sum(weeks.map((week) => week.left)),
      price * sum(weeks.map((week) => week.missed)),
    ];
    const [none, floor, all] = VIEWS.map((view) => {
      const { ledger } = amongAll[view];
      return {
        left: holdCost * sum(ledger.left[row]!),
        missed: price * sum(ledger.lost[row]!),
        all: sum(ledger.cost[row]!),
      };
    });
    costs[price] = {
      you: { left, missed, all: left + missed },
      none: none!,
      floor: floor!,
      "all-sales": all!,
    };
    const paid = ({ left, missed }: Bill) => holdCost * left + price * missed;
    const { planners } = opened;
    everywhere[price] = {
      same: paid(opened.sameOrder),
      none: paid(planners.none),
      floor: paid(planners.floor),
      "all-sales": paid(planners["all-sales"]),
    };
    const more = (paidWith: (view: View) => number, without: Record<View, Bill>) =>
      VIEWS.filter((view) => paidWith(view) > paid(without[view])).length;
    misled[price] = {
      here: more((view) => costs[price]![view].all, withoutSeason[shop.rows[row]!]!),
      everywhere: more((view) => paid(planners[view]), opened.withoutSeason),
    };
  }

  // The season of the planner that believes its record, as Python's had it on each morning.
  const seasons = games[0]!.amongAll.none.season;
  const record = weeks.map(({ sold }) => sold);
  const forecasts = weeks.slice(2).map((_, week) => {
    const three = weeks.slice(week, week + 3);
    return {
      forecast: forecastByHand(shop, row, record.slice(0, week), seasons[week]!),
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
    shelves: opened.shelves,
    everywhere,
    misled,
  };
}

const WORDS = "no one two three four five six seven eight nine ten eleven twelve".split(" ");
const count = (word: string) => (WORDS.includes(word) ? WORDS.indexOf(word) : Number(word));
const often = (word: string) =>
  word === "once" ? 1 : word === "twice" ? 2 : count(word.replace(/ times$/, ""));
const tenths = (euros: string) => Math.round(Number(euros) * 10);
const OFTEN = "(once|twice|\\S+ times)";

/** Under 3% apart, the page says that it hardly matters. */
const close = (none: number, all: number) => none !== all && Math.abs(none - all) / all < 0.03;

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
    /^Here it hardly matters: the planner that believes its record paid about as much as the one that also sees missed sales\.$/,
    (_, { costs }) => close(costs[price]!.none.all, costs[price]!["all-sales"].all),
  ],
  [
    /^Here it makes no difference: the planner that believes its record paid exactly as much as the one that also sees missed sales\.$/,
    (_, { costs }) => costs[price]!.none.all === costs[price]!["all-sales"].all,
  ],
  [
    /^Believing the record cost €(\d+\.\d\d) more than also seeing the missed sales\.$/,
    ([more], { costs }) => {
      const { none, "all-sales": all } = costs[price]!;
      return tenths(more!) === none.all - all.all && none.all > all.all && !close(none.all, all.all);
    },
  ],
  [
    /^Believing the record even cost €(\d+\.\d\d) less than also seeing the missed sales\.$/,
    ([less], { costs }) => {
      const { none, "all-sales": all } = costs[price]!;
      return tenths(less!) === all.all - none.all && none.all < all.all && !close(none.all, all.all);
    },
  ],
];

/** How much less than `whole` that is, in percent. */
const less = (part: number, whole: number) => 100 - (100 * part) / whole;

const EVERYWHERE = (price: number): Check[] => [
  [/^One shelf can be luck\.$/, () => true],
  [
    /^Over all of them, the planners paid (\d+)%(?: to (\d+)%)? less than the same order every week\.$/,
    ([from, to = from], { everywhere }) => {
      const { same, ...planners } = everywhere[price]!;
      const saved = Object.values(planners).map((one) => less(one, same));
      return +from! === Math.round(Math.min(...saved)) && +to! === Math.round(Math.max(...saved));
    },
  ],
  [
    /^What the record hides hardly mattered: believing the record (cost|even cost) (\d\.\d)% (more|less) than also seeing the missed sales\.$/,
    ([cost, percent, way], { everywhere }) => {
      const { none, "all-sales": all } = everywhere[price]!;
      const right = none > all ? ["cost", "more"] : ["even cost", "less"];
      return `${cost} ${way}` === right.join(" ") && close(none, all) && percent === Math.abs(less(none, all)).toFixed(1);
    },
  ],
];

/** One sentence if as many of the three were misled here as everywhere, and otherwise two. */
const SEASON = ({ here, everywhere }: Facts["misled"][number]): Check[] => {
  const some = (n: number) => ["none", "one", "two", "all three"][n];
  if (here === everywhere) {
    return [
      [
        /^This half year that cost (.+) of them more than expecting no season, here and over all (\d+) shelves\.$/,
        ([planners, shelves], f) => planners === some(here) && +shelves! === f.shelves,
      ],
    ];
  }
  return [
    [
      /^Over all (\d+) shelves, that cost (.+) of them more this half year than expecting no season\.$/,
      ([shelves, planners], f) => planners === some(everywhere) && +shelves! === f.shelves,
    ],
    [/^Here it cost (.+) of them more\.$/, ([planners]) => planners === some(here)],
  ];
};

/** Everything that depends on the game, as the page shows it at the end. */
export interface Shown {
  /** Title and the text right below it. */
  outcome: string;
  reported: string;
  real: string;
  verdict: string;
  /** For each price of a missed sale, in tenths of a euro. */
  prices: Record<
    number,
    {
      answer: string;
      bars: { who: string; cost: string; parts: string }[];
      /** What it says below the bars about the visitor's bill, or nothing. */
      won: string;
      everywhere: { title: string; text: string; rows: { who: string; cost: string }[] };
      season: string;
    }
  >;
}

const sentences = (text: string) =>
  text
    .replace(/\s+/g, " ")
    .trim()
    .split(/(?<=\.) (?=\S)/);

/** One line for each thing on the page that isn't true. */
export function audit(shown: Shown, f: Facts): string[] {
  const problems: string[] = [];
  /** With `all`, each check needs its sentence too. */
  const judge = (text: string, checks: Check[], all = false) => {
    for (const [pattern] of all ? checks : []) {
      if (!sentences(text).some((one) => pattern.test(one))) problems.push(`left out: ${pattern.source}`);
    }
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
  for (const [price, { answer, bars, won, everywhere, season }] of Object.entries(shown.prices)) {
    const costs = f.costs[+price]!;
    const { you, ...planners } = costs;
    const least = Math.min(...Object.values(planners).map(({ all }) => all));
    same(`won at ${price}`, won, you.all < least ? "You paid less than all three planners." : "");
    same("title", everywhere.title, `All ${f.shelves} shelves that opened that morning`);
    judge(everywhere.text, EVERYWHERE(+price), true);
    const whole = (amount: number) =>
      `€${String(Math.round(amount / 10)).replace(/\B(?=(\d{3})+$)/g, ",")}`;
    const { same: usual, ...theirs } = f.everywhere[+price]!;
    same(
      `all shelves at ${price}`,
      everywhere.rows.map(({ who, cost }) => `${who}: ${cost}`).join("; "),
      [
        `${SAME}: ${whole(usual)}`,
        ...VIEWS.map((view) => `${PEOPLE[view]}: ${whole(theirs[view])}`),
      ].join("; "),
    );
    judge(season, SEASON(f.misled[+price]!), true);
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
