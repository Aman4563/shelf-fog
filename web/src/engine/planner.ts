/**
 * The study's planner with a moving average and the tuner "share": it orders up to level x forecast,
 * where the forecast covers the three weeks until the next order can arrive, minus what is on the
 * shelf and on its way. It reads a shop log. If that shop is a part of a larger one, it also gets what
 * the planner of the larger one had learned by the same morning.
 *
 * Each function follows the Python one of the same purpose step by step, so that even the last bit
 * of each number is the same. Don't rearrange the arithmetic.
 */
import { weeksOnRecord, type ShopLog } from "./log";
import { mean, sum, sumDown, weekNumber, wholeUnits } from "./numbers";

/**
 * "none" believes the record, "floor" puts the forecast then in force in place of a week that ended
 * empty, if that is higher. "all-sales" is a yardstick: its log holds all that was wanted.
 */
export type View = "none" | "floor" | "all-sales";

export interface PlannerSettings {
  readonly window: number;
  readonly startLevel: number;
  /** The share of empty shelves that the tuner aims at. */
  readonly target: number;
}

/**
 * What a planner learns from all shelves of its shop together. Everything else is about one shelf. So
 * with these from a larger shop, a planner orders for a few of its shelves exactly what is ordered for
 * them there.
 */
export interface Shared {
  /** The season factors of each morning, [order][week number]. */
  readonly seasons: readonly (readonly number[])[];
  /** The level of each order. */
  readonly levels: readonly number[];
}

export interface Planner {
  readonly view: View;
  readonly settings: PlannerSettings;
  /** Null for a planner that learns from its own shelves alone. */
  readonly shared: Shared | null;
  /** The level of the latest order. */
  readonly level: number;
  /** The forecast behind each order so far, [order][row]: units over three weeks. */
  readonly issued: readonly (readonly number[])[];
  /** The level of each order so far. */
  readonly levels: readonly number[];
}

/** 0 to 3 in steps of 0.125, then to 6 in steps of 0.25. */
export const LEVELS: readonly number[] = [
  ...Array.from({ length: 25 }, (_, i) => i / 8),
  ...Array.from({ length: 12 }, (_, i) => 3 + (i + 1) / 4),
];

const COVER = 3; // the weeks that an order must last for
const TUNE_EVERY = 4;
const TUNE_OVER = 13;
// The mean that stands in for a missing forecast, as in Python. A game can't reach it: the real
// history marks no week as ended empty, and every later week has a forecast. So no parity test
// would see a change of this number.
const USUAL_OVER = 13;
const YEAR = 52;

export function newPlanner(
  view: View,
  settings: PlannerSettings,
  shared: Shared | null = null,
): Planner {
  return { view, settings, shared, level: settings.startLevel, issued: [], levels: [] };
}

/** For each week, the mean of the last `window` usable values before it; NaN where there is none. */
function meanBefore(values: readonly number[], usable: readonly boolean[], window: number) {
  const sums = [0];
  let count = 0;
  return Array.from({ length: values.length + 1 }, (_, week) => {
    if (week > 0 && usable[week - 1]) sums[++count] = sums[count - 1]! + values[week - 1]!;
    const first = Math.max(count - window, 0);
    return count > first ? (sums[count]! - sums[first]!) / (count - first) : NaN;
  });
}

/** A factor for each week number, shared by all rows. All are 1 until a full year was seen. */
export function seasonFactors(
  values: readonly (readonly number[])[],
  usable: readonly (readonly boolean[])[],
  firstWeek: string,
): number[] {
  const factors = Array<number>(54).fill(1);
  const count = sumDown(usable.map((row) => row.map(Number)));
  if (count.filter((n) => n > 0).length < YEAR) return factors;
  const total = sumDown(values.map((row, i) => row.map((value, t) => value * Number(usable[i]![t]))));
  const times = Array<number>(54).fill(0);
  const sums = Array<number>(54).fill(0);
  count.forEach((n, week) => {
    if (n === 0) return;
    const number = weekNumber(firstWeek, week);
    times[number]! += 1;
    sums[number]! += total[week]! / n;
  });
  const means = sums.map((value, number) => value / Math.max(times[number]!, 1));
  const known = means.filter((value) => value > 0);
  if (known.length === 0) return factors;
  const usual = mean(known);
  return factors.map((one, number) => (means[number]! > 0 ? means[number]! / usual : one));
}

/** What a forecast may learn from, under one view of the empty shelf. */
export function repair(log: ShopLog, planner: Planner) {
  const weeks = weeksOnRecord(log);
  const before = weeks - planner.issued.length; // weeks without a forecast of this planner
  const usable = log.sold.map((row, i) => {
    let sold = false;
    return row.map((units, t) => {
      sold ||= units > 0;
      return sold && !log.notObserved[i]![t];
    });
  });
  const values = log.sold.map((row, i) => {
    if (planner.view !== "floor") return [...row];
    const atLeast = log.endedEmpty[i]!.map((empty, t) => empty && usable[i]![t]!);
    const usual = meanBefore(
      row,
      usable[i]!.map((live, t) => live && !atLeast[t]),
      USUAL_OVER,
    );
    return row.map((units, t) => {
      if (!atLeast[t]) return units;
      const issued = t < before ? NaN : planner.issued[t - before]![i]! / COVER;
      const forecast = issued >= 0 ? issued : usual[t]!; // NaN fails the comparison
      return forecast > units ? forecast : units;
    });
  });
  return { values, usable };
}

/** Units expected in the next three weeks together, per row. */
function forecast(log: ShopLog, planner: Planner): number[] {
  const weeks = weeksOnRecord(log);
  const { values, usable } = repair(log, planner);
  const factors = planner.shared
    ? planner.shared.seasons[planner.issued.length]!
    : seasonFactors(values, usable, log.firstWeek);
  const factor = (week: number) => factors[weekNumber(log.firstWeek, week)]!;
  const past = Array.from({ length: weeks }, (_, week) => factor(week));
  const coming = sum(Array.from({ length: COVER }, (_, k) => factor(weeks + k)));
  return values.map((row, i) => {
    const level = meanBefore(
      row.map((value, t) => value / past[t]!),
      usable[i]!,
      planner.settings.window,
    )[weeks]!;
    return (Number.isNaN(level) ? 0 : level) * coming;
  });
}

/** One step up if shelves emptied more often than the target, one step down if less often. */
function tune(log: ShopLog, level: number, target: number): number {
  const since = Math.max(weeksOnRecord(log) - TUNE_OVER, log.since, 0);
  let emptied = 0;
  let judged = 0;
  log.endedEmpty.forEach((row, i) => {
    for (let t = since; t < row.length; t++) {
      if (log.notObserved[i]![t] || log.nothingToSell[i]![t]) continue;
      judged++;
      if (row[t]) emptied++;
    }
  });
  if (judged === 0) return level;
  const change = Math.sign(emptied / judged - target);
  return LEVELS[Math.min(Math.max(LEVELS.indexOf(level) + change, 0), LEVELS.length - 1)]!;
}

/** The order for the coming week, and the planner with its new notes. */
export function planOrder(planner: Planner, log: ShopLog): { order: number[]; planner: Planner } {
  const { issued: before, shared } = planner;
  const asked = before.length;
  if (asked !== weeksOnRecord(log) - log.since) throw new Error("a planner runs one shop, in order");
  const due = asked > 0 && asked % TUNE_EVERY === 0;
  const own = () => (due ? tune(log, planner.level, planner.settings.target) : planner.level);
  const level = shared ? shared.levels[asked]! : own();
  const total = forecast(log, planner);
  const order = total.map((units, i) => {
    const [next, later] = log.transit[i]!.at(-1)!;
    return wholeUnits(level * units - (log.shelf[i]!.at(-1)! + next + later));
  });
  const issued = [...before, total];
  return { order, planner: { ...planner, level, issued, levels: [...planner.levels, level] } };
}
