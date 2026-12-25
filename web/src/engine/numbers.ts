/**
 * Arithmetic that must give the same bits as the Python study.
 */

/** Far above any shop, as in the study's `rules.py`. */
export const MOST_UNITS = 1_000_000_000;

/** Round half to even, and never below zero: 0.5 gives 0, 2.5 gives 2 and 3.5 gives 4. */
export function wholeUnits(value: number): number {
  if (!Number.isFinite(value) || value > MOST_UNITS) throw new Error(`order: ${value}`);
  if (value <= 0) return 0;
  const below = Math.floor(value);
  const rest = value - below;
  return rest > 0.5 || (rest === 0.5 && below % 2 === 1) ? below + 1 : below;
}

/**
 * The sum of numbers in a row, added in NumPy's order. From 8 numbers on, NumPy keeps 8 running
 * sums and joins them in pairs, which can end in another last bit than adding from left to right.
 */
export function sum(values: readonly number[]): number {
  const n = values.length;
  if (n > 128) throw new Error("sum: more numbers than the engine ever adds");
  let total = 0;
  let next = 0;
  if (n >= 8) {
    const part = values.slice(0, 8);
    for (next = 8; next < n - (n % 8); next += 8) {
      for (let k = 0; k < 8; k++) part[k]! += values[next + k]!;
    }
    total =
      part[0]! + part[1]! + (part[2]! + part[3]!) + (part[4]! + part[5]! + (part[6]! + part[7]!));
  }
  for (; next < n; next++) total += values[next]!;
  return total;
}

export const mean = (values: readonly number[]): number => sum(values) / values.length;

/** The sum of each column, added line by line, as NumPy does across rows. */
export function sumDown(lines: readonly (readonly number[])[]): number[] {
  const total = lines[0]!.slice();
  for (const line of lines.slice(1)) line.forEach((value, i) => (total[i]! += value));
  return total;
}

const DAY = 86_400_000;

/** The ISO week number of the week that starts `weeks` after the Monday `firstWeek`. */
export function weekNumber(firstWeek: string, weeks: number): number {
  // A week belongs to the year of its Thursday.
  const thursday = Date.parse(firstWeek) + (7 * weeks + 3) * DAY;
  const year = new Date(thursday).getUTCFullYear();
  return Math.floor((thursday - Date.UTC(year, 0, 1)) / (7 * DAY)) + 1;
}
