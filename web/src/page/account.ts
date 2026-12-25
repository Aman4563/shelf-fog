/** What the half year comes to, worked out from the log and from what the end gives out. */
import type { Ending, ShelfLog } from "./messages";

const sum = (values: readonly number[]): number => values.reduce((a, b) => a + b, 0);

/** Weeks that an order must last for. A forecast covers them together, as in the study. */
const COVER = 3;

/** One week as a shop can know it. */
export interface Week {
  arrived: number;
  /** All that could be sold: what was left, and what arrived. */
  start: number;
  sold: number;
  left: number;
  ordered: number;
  endedEmpty: boolean;
  nothingToSell: boolean;
}

/** The log as it was after the first `weeks` weeks. */
export const upTo = (log: ShelfLog, weeks: number): ShelfLog => ({
  ...log,
  sold: log.sold.slice(0, weeks),
  endedEmpty: log.endedEmpty.slice(0, weeks),
  nothingToSell: log.nothingToSell.slice(0, weeks),
  ordered: log.ordered.slice(0, weeks),
  shelf: log.shelf.slice(0, weeks + 1),
  transit: log.transit.slice(0, weeks + 1),
});

export const weeksOf = (log: ShelfLog): Week[] =>
  log.sold.map((sold, t) => ({
    arrived: log.transit[t]![0],
    start: log.shelf[t]! + log.transit[t]![0],
    sold,
    left: log.shelf[t + 1]!,
    ordered: log.ordered[t]!,
    endedEmpty: log.endedEmpty[t]!,
    nothingToSell: log.nothingToSell[t]!,
  }));

export function totals(log: ShelfLog, ending: Ending) {
  const wanted = sum(ending.wanted);
  const sold = sum(log.sold);
  const emptied = log.sold.map((_, t) => t).filter((t) => log.endedEmpty[t]);
  return {
    wanted,
    sold,
    missed: wanted - sold,
    empty: emptied.length,
    /** Weeks with an empty shelf in which somebody wanted more. */
    hid: emptied.filter((t) => ending.wanted[t]! > log.sold[t]!).length,
  };
}

/** One forecast beside what came: the first of its three weeks, and units over all three. */
export interface Judged {
  week: number;
  forecast: number;
  sold: number;
  wanted: number;
  /** The shelf was empty at the end of one of the three weeks, so the record may have missed some. */
  dark: boolean;
}

/** Every forecast whose three weeks were all played. */
export const judged = (log: ShelfLog, ending: Ending): Judged[] =>
  ending.forecast.slice(0, 1 - COVER).map((forecast, week) => ({
    week,
    forecast,
    sold: sum(log.sold.slice(week, week + COVER)),
    wanted: sum(ending.wanted.slice(week, week + COVER)),
    dark: log.endedEmpty.slice(week, week + COVER).includes(true),
  }));

/** Units that a forecast was off, on average. */
export const meanError = (forecasts: readonly Judged[], by: "sold" | "wanted"): number =>
  sum(forecasts.map((one) => Math.abs(one.forecast - one[by]))) / forecasts.length;
