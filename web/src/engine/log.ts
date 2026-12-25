/**
 * What a shop can know, and nothing else: the study's `ShopLog` for shops whose rows all open on the
 * same morning. It holds no demand, no lost sales and no cost.
 */

/** Units on the shelf, and on their way: the first of the two arrives next. */
export interface Stock {
  readonly shelf: readonly number[];
  readonly transit: readonly (readonly [number, number])[];
}

/** What a shop sees of one week, one entry per row. */
export interface Observed {
  readonly sold: readonly number[];
  /** Everything available was sold, so at least `sold` units were wanted. */
  readonly endedEmpty: readonly boolean[];
  /** There is no usable record of the week. */
  readonly notObserved: readonly boolean[];
  /** The shelf was bare all along. */
  readonly nothingToSell: readonly boolean[];
}

/** Sales from before the first order, [row][week]. */
export interface History {
  readonly sold: readonly (readonly number[])[];
  readonly notObserved: readonly (readonly boolean[])[];
}

/**
 * Everything is [row][week], counted from the week of `firstWeek`. `shelf` and `transit` have one
 * week more, because they also hold this morning. The shop runs the rows from the week `since` on.
 */
export interface ShopLog {
  readonly rows: readonly string[];
  readonly firstWeek: string;
  readonly since: number;
  readonly sold: readonly (readonly number[])[];
  readonly endedEmpty: readonly (readonly boolean[])[];
  readonly notObserved: readonly (readonly boolean[])[];
  readonly nothingToSell: readonly (readonly boolean[])[];
  readonly ordered: readonly (readonly number[])[];
  readonly shelf: readonly (readonly number[])[];
  readonly transit: readonly (readonly (readonly [number, number])[])[];
}

export const weeksOnRecord = (log: ShopLog): number => log.sold[0]!.length;

/** The log on the morning before the first order. */
export function openLog(
  rows: readonly string[],
  firstWeek: string,
  history: History,
  stock: Stock,
): ShopLog {
  const past = history.sold[0]!.length;
  const nothing = () => history.sold.map((row) => row.map(() => false));
  const before = <T>(now: (row: number) => T, empty: () => T) =>
    rows.map((_, row) => [...Array.from({ length: past }, empty), now(row)]);
  return {
    rows: [...rows],
    firstWeek,
    since: past,
    sold: history.sold.map((row) => [...row]),
    endedEmpty: nothing(),
    notObserved: history.notObserved.map((row) => [...row]),
    nothingToSell: nothing(),
    ordered: history.sold.map((row) => row.map(() => 0)),
    shelf: before(
      (row) => stock.shelf[row]!,
      () => 0,
    ),
    transit: before(
      (row): [number, number] => [...stock.transit[row]!],
      (): [number, number] => [0, 0],
    ),
  };
}

/** The log after one more week: its order, what was seen, and the next morning. */
export function append(
  log: ShopLog,
  order: readonly number[],
  seen: Observed,
  stock: Stock,
): ShopLog {
  const grown = <T>(part: readonly (readonly T[])[], last: readonly T[]) =>
    part.map((row, i) => [...row, last[i]!]);
  return {
    rows: log.rows,
    firstWeek: log.firstWeek,
    since: log.since,
    sold: grown(log.sold, seen.sold),
    endedEmpty: grown(log.endedEmpty, seen.endedEmpty),
    notObserved: grown(log.notObserved, seen.notObserved),
    nothingToSell: grown(log.nothingToSell, seen.nothingToSell),
    ordered: grown(log.ordered, order),
    shelf: grown(log.shelf, stock.shelf),
    transit: grown(log.transit, stock.transit),
  };
}
