// The rules of the check, fixed before anything was measured.

/** The largest relative difference that still counts as a match. */
export const TOLERANCE = 0.01;
/** Differences up to this size always match: 1% of almost nothing is smaller than rounding noise. */
export const FLOOR = 1e-4;
/** One forecast must take less than this. */
export const LIMIT_MS = 3000;
/** How much slower the test loop must run for a timing to count. The setting asks for 4 times. */
export const LEAST_SLOWDOWN = 3;

/** JSON has no NaN, so the reference file writes a missing week as null. */
export function toInput(values) {
  return Float32Array.from(values, (value) => value ?? Number.NaN);
}

export function compare(expected, got) {
  const want = expected.flat();
  let largestDifference = 0;
  let largestRelative = 0;
  let usedFloor = 0;
  let matches = want.length > 0 && want.length === got.length;
  for (const [i, value] of want.entries()) {
    const difference = Math.abs(got[i] - value);
    const withinTolerance = difference <= TOLERANCE * Math.abs(value);
    if (!withinTolerance && difference <= FLOOR) usedFloor += 1;
    else if (!withinTolerance) matches = false;
    largestDifference = Math.max(largestDifference, difference);
    if (difference > 0) {
      largestRelative = Math.max(largestRelative, difference / Math.abs(value));
    }
  }
  return { matches, values: want.length, largestDifference, largestRelative, usedFloor };
}

/** keep is null when the timing doesn't count. */
export function verdict(cases, forecastsMs, slowdown) {
  const accurate = cases.length > 0 && cases.every((one) => one.matches);
  const slowestMs = forecastsMs.length ? Math.max(...forecastsMs) : Number.POSITIVE_INFINITY;
  const slowed = slowdown >= LEAST_SLOWDOWN;
  const keep = !accurate ? false : slowed ? slowestMs < LIMIT_MS : null;
  return { keep, accurate, slowestMs, slowdown };
}
