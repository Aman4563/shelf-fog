/**
 * Every sentence that depends on the game. Each one follows from the numbers it is given, so none of
 * them takes for granted who paid less or whether anything was missed.
 */
import { judged, meanError, totals, weeksOf } from "./account";
import type { Bill, Ending, ShelfLog } from "./messages";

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

export const average = (log: ShelfLog): string => {
  const mean = log.before.reduce((a, b) => a + b, 0) / log.before.length;
  return mean < 1 ? "less than one" : `about ${Math.round(mean)}`;
};

export const before = (log: ShelfLog): string =>
  `In the 13 weeks before you, it sold ${average(log)} a week, never more than ${Math.max(...log.before)}.`;

/** One week, as the shop knows it. With the ending, as it was. */
export function week(log: ShelfLog, t: number, ending?: Ending | null): Piece[] {
  const { sold, left, endedEmpty, nothingToSell } = weeksOf(log)[t]!;
  const name = `Week ${t + 1}: `;
  if (ending) {
    const missed = ending.wanted[t]! - sold;
    const rest: Piece[] =
      missed > 0 ? [{ pack: "missed" }, `${missed} missed.`] : [{ pack: "left" }, `${left} left over.`];
    return [`${name}people wanted ${ending.wanted[t]}. `, { pack: "sold" }, `${sold} sold, `, ...rest];
  }
  if (nothingToSell) return [`${name}nothing to sell, so nobody knows what was wanted.`];
  if (endedEmpty) {
    return [name, { pack: "sold" }, `${sold} sold, then the shelf was empty. At least ${sold} wanted.`];
  }
  return [name, { pack: "sold" }, `${sold} sold, `, { pack: "left" }, `${left} left over.`];
}

/** What the packs of the lifted picture stand for. */
export const KEY: readonly Piece[] = [
  "One pack is one unit: ",
  { pack: "sold" },
  "sold, ",
  { pack: "left" },
  "left over, ",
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
  "all-sales": { name: "Planner shown everything", about: "no shop has this" },
};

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

/** Does believing the record matter at this price? Under 3% it hardly does. */
export function answer(ending: Ending, lostSale: number, holdCost: number): string {
  const cost = ({ left, missed }: Bill) => holdCost * left + lostSale * missed;
  const [none, all] = [cost(ending.bills.none), cost(ending.bills["all-sales"])];
  const gap = none - all;
  if (gap === 0) {
    return "Here it makes no difference: the planner that believes its record paid exactly as much as the one shown everything.";
  }
  if (100 * Math.abs(gap) < 3 * all) {
    return "Here it hardly matters: the planner that believes its record paid about as much as the one shown everything.";
  }
  return gap > 0
    ? `Believing the record cost ${euro(gap)} more than being shown everything.`
    : `Believing the record even cost ${euro(-gap)} less than being shown everything.`;
}
