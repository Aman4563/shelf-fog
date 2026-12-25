/**
 * Every sentence that depends on the game. Each one follows from the numbers it is given, so none of
 * them takes for granted who paid less or whether anything was missed.
 */
import type { View } from "../engine/game";
import { judged, meanError, totals, weeksOf } from "./account";
import type { Bill, Ending, Shelf, ShelfLog } from "./messages";

/** A text with small packs between the words, drawn like those on the shelf. */
export type Piece = string | { pack: "sold" | "left" | "missed" };
export const plain = (text: readonly Piece[]): string =>
  text.filter((piece) => typeof piece === "string").join("");

const NUMBERS = "no one two three four five six seven eight nine ten eleven twelve".split(" ");
const inWords = (n: number) => NUMBERS[n] ?? String(n);
const times = (n: number) => (n === 1 ? "once" : n === 2 ? "twice" : `${inWords(n)} times`);
const missedSales = (n: number) => `${n} missed ${n === 1 ? "sale" : "sales"}`;
/** Amounts are whole tenths of a euro. */
export const euro = (tenths: number): string => `€${(tenths / 10).toFixed(2)}`;

export const average = ({ before }: Shelf): string => {
  const mean = before.reduce((a, b) => a + b, 0) / before.length;
  return mean < 1 ? "less than one" : `about ${Math.round(mean)}`;
};

export const before = (log: ShelfLog): string =>
  `In the 13 weeks before you, it sold ${average(log)} a week, never more than ${Math.max(...log.before)}.`;

/** One week, as the shop knows it. With the ending, as it was. A pack and what it stands for stay on one line. */
export function week(log: ShelfLog, t: number, ending?: Ending | null): Piece[] {
  const { sold, left, endedEmpty, nothingToSell } = weeksOf(log)[t]!;
  const name = `Week ${t + 1}: `;
  if (ending) {
    const missed = ending.wanted[t]! - sold;
    const rest: Piece[] =
      missed > 0
        ? [{ pack: "missed" }, `${missed}\u00a0missed.`]
        : [{ pack: "left" }, `${left}\u00a0left\u00a0over.`];
    return [`${name}people wanted ${ending.wanted[t]}. `, { pack: "sold" }, `${sold}\u00a0sold, `, ...rest];
  }
  if (nothingToSell) return [`${name}nothing to sell, so nobody knows what was wanted.`];
  if (endedEmpty) {
    return [name, { pack: "sold" }, `${sold}\u00a0sold, then the shelf was empty. At least ${sold} wanted.`];
  }
  return [
    name,
    { pack: "sold" },
    `${sold}\u00a0sold, `,
    { pack: "left" },
    `${left}\u00a0left\u00a0over.`,
  ];
}

/** What the packs of the lifted picture stand for. */
export const KEY: readonly Piece[] = [
  "One pack is one unit: ",
  { pack: "sold" },
  "sold, ",
  { pack: "left" },
  "left\u00a0over, ",
  { pack: "missed" },
  "missed.",
];

/** The title of the end, what stands below it, and why even that number has a limit. */
export function outcome(log: ShelfLog, ending: Ending) {
  const { wanted, sold, missed, empty, hid } = totals(log, ending);
  const limit = `And ${wanted} is only what the real shop sold. Its own shelf may have been empty too, so even this number can be too low.`;
  if (missed === 0) {
    const tail =
      empty === 0
        ? "The shelf never ended empty, so your record hid nothing. The price of that is the stock left over."
        : `The shelf ended empty ${times(empty)}, and nobody wanted more. Your record can’t tell you that.`;
    return { head: `People wanted\u00a0${wanted}, and you sold them all.`, tail: [tail], limit };
  }
  const tail: Piece[] =
    missed === 1
      ? ["The ", { pack: "missed" }, "one missed sale is in no record."]
      : ["The ", { pack: "missed" }, `${missedSales(missed)} are in no record.`];
  tail.push(` The shelf ended empty ${times(empty)}.`);
  if (hid < empty) {
    tail.push(` In ${inWords(hid)} of those weeks somebody wanted more.`);
  } else if (empty > 1) {
    tail.push(" Each time somebody wanted more.");
  }
  // The numbers stay on the line of the word before them.
  return { head: `People wanted\u00a0${wanted}. You\u00a0sold\u00a0${sold}.`, tail, limit };
}

/** The forecast's error in the shop's report and the real one, and what that means. */
export function verdict(log: ShelfLog, ending: Ending) {
  const forecasts = judged(log, ending);
  const [bySales, byDemand] = [meanError(forecasts, "sold"), meanError(forecasts, "wanted")];
  const [reported, real] = [bySales.toFixed(1), byDemand.toFixed(1)];
  const { missed } = totals(log, ending);
  let text = `The report shows only the ${byDemand > bySales ? "smaller" : "larger"} number. Nobody in the shop can see the other one.`;
  if (missed === 0) text = "Both are the same, because your record hid nothing.";
  else if (reported === real) {
    text = `Both come out the same here, although your record hid ${missedSales(missed)}.`;
  }
  return { reported, real, text };
}

const PEOPLE = {
  you: { name: "You", about: "" },
  none: { name: "Planner that believes its record", about: "learns from sales only" },
  floor: {
    name: "Planner that corrects sold-out weeks",
    about: "counts them as at least what it expected",
  },
  "all-sales": {
    name: "Planner that also sees missed sales",
    about: "week by week, afterwards; no shop can",
  },
};
const PLANNERS: View[] = ["none", "floor", "all-sales"];

/** What a bill comes to at one price of a missed sale. All prices are tenths of a euro. */
const costs =
  (lostSale: number, holdCost: number) =>
  ({ left, missed }: Bill): number =>
    holdCost * left + lostSale * missed;
/** Under 3% apart it hardly matters who paid less. */
const close = (gap: number, all: number) => 100 * Math.abs(gap) < 3 * all;

/** What each of the four paid, at one price of a missed sale. Prices are tenths of a euro. */
export function bills(ending: Ending, lostSale: number, holdCost: number) {
  return (Object.keys(PEOPLE) as (keyof typeof PEOPLE)[]).map((who) => {
    const bill = ending.bills[who];
    const [left, missed] = [holdCost * bill.left, lostSale * bill.missed];
    return {
      ...PEOPLE[who],
      left,
      missed,
      cost: euro(left + missed),
      parts: `${euro(left)} for stock left over, ${euro(missed)} for missed sales`,
    };
  });
}

/** Does believing the record matter at this price, on this shelf? */
export function answer({ bills }: Ending, lostSale: number, holdCost: number): string {
  const [none, all] = [bills.none, bills["all-sales"]].map(costs(lostSale, holdCost)) as [number, number];
  const gap = none - all;
  if (gap === 0) {
    return "Here it makes no difference: the planner that believes its record paid exactly as much as the one that also sees missed sales.";
  }
  if (close(gap, all)) {
    return "Here it hardly matters: the planner that believes its record paid about as much as the one that also sees missed sales.";
  }
  return gap > 0
    ? `Believing the record cost ${euro(gap)} more than also seeing the missed sales.`
    : `Believing the record even cost ${euro(-gap)} less than also seeing the missed sales.`;
}

/** Said only if it is so. In every other case the bars say enough. */
export function won({ bills }: Ending, lostSale: number, holdCost: number): string {
  const cost = costs(lostSale, holdCost);
  const least = PLANNERS.every((view) => cost(bills.you) < cost(bills[view]));
  return least ? "You paid less than all three planners." : "";
}

/** How bills compare with another one, by their differences to it in whole percent. */
function compared(differences: readonly number[]): string {
  const [low, high] = [Math.min(...differences), Math.max(...differences)];
  if (low === 0 && high === 0) return "about as much as";
  if (low < 0 && high > 0) return `between ${-low}% less and ${high}% more than`;
  const [from, to, way] = low < 0 ? [-high, -low, "less"] : [low, high, "more"];
  return `${from === to ? "" : `${from}% to `}${to}% ${way} than`;
}

/** One shelf in its place: what each way to order cost on all shelves of the first morning together. */
export function everywhere({ opened }: Ending, lostSale: number, holdCost: number) {
  const cost = costs(lostSale, holdCost);
  const same = cost(opened.sameOrder);
  const planners = PLANNERS.map((view) => ({ ...PEOPLE[view], paid: cost(opened.planners[view]) }));
  const whole = (tenths: number) => `€${Math.round(tenths / 10).toLocaleString("en-US")}`;
  const differences = planners.map(({ paid }) => Math.round((100 * (paid - same)) / same));

  const [none, all] = [cost(opened.planners.none), cost(opened.planners["all-sales"])];
  const gap = none - all;
  const percent = ((100 * Math.abs(gap)) / all).toFixed(1);
  const believing =
    percent === "0.0"
      ? "cost about as much as"
      : gap > 0
        ? `cost ${percent}% more than`
        : `even cost ${percent}% less than`;
  return {
    title: `All ${opened.shelves} shelves that opened that morning`,
    text:
      `One shelf can be luck. Over all of them, the planners paid ${compared(differences)} the same ` +
      `order every week. What the record hides ${close(gap, all) ? "hardly " : ""}mattered: believing ` +
      `the record ${believing} also seeing the missed sales.`,
    rows: [
      {
        name: "The same order every week",
        about: "each shelf its own past average, as the button proposes",
        cost: whole(same),
      },
      ...planners.map(({ name, about, paid }) => ({ name, about, cost: whole(paid) })),
    ],
  };
}

/** What last year's season did to the planners, which had expected it again. */
export function seasonal({ bills, withoutSeason, opened }: Ending, lostSale: number, holdCost: number): string {
  const cost = costs(lostSale, holdCost);
  const dearer = (paid: Record<View, Bill>, without: Record<View, Bill>) =>
    ["none", "one", "two", "all three"][
      PLANNERS.filter((view) => cost(paid[view]) > cost(without[view])).length
    ]!;
  const here = dearer(bills, withoutSeason);
  const all = dearer(opened.planners, opened.withoutSeason);
  if (here === all) {
    return `This half year that cost ${all} of them more than expecting no season, here and over all ${opened.shelves} shelves.`;
  }
  return (
    `Over all ${opened.shelves} shelves, that cost ${all} of them more this half year than expecting no ` +
    `season. Here it cost ${here} of them more.`
  );
}
