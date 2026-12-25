/** Ways to play half a year, as a visitor might, and what comes of them, worked out by hand. */
import type { DemandData, ShopData } from "../src/engine/game";

export const ORDERS = 24;

/** Small numbers that look random and are the same on every run. */
export function chance(seed: number): () => number {
  let state = seed;
  return () => (state = (state * 48271) % 2147483647) / 2147483647;
}

const average = (shop: ShopData, row: number) => {
  const last = shop.history.sold[row]!.slice(-13);
  return last.reduce((a, b) => a + b, 0) / last.length;
};

/** Gives the 24 orders that still arrive. */
export type Way = (shop: ShopData, row: number) => number[];
const steady = (units: number) => Array<number>(ORDERS).fill(units);

export const WAYS: Record<string, Way> = {
  "nothing ordered": () => steady(0),
  "the past average": (shop, row) => steady(Math.round(average(shop, row))),
  "far too much": (shop, row) => steady(Math.round(3 * average(shop, row)) + 5),
  "by chance": (shop, row) => {
    const next = chance(1000 + row);
    return steady(0).map(() => Math.floor(next() * (2 * average(shop, row) + 3)));
  },
  // Someone who keeps a little more than the average on its way, and stops for a week in between.
  careful: (shop, row) =>
    steady(Math.ceil(1.2 * average(shop, row))).map((n, week) => (week % 6 === 5 ? 0 : n)),
  "one single order": (shop, row) =>
    steady(0).map((_, week) => (week === 3 ? Math.ceil(9 * average(shop, row)) : 0)),
};

/** One product's half year in a few lines that share nothing with the engine. */
export function byHand(shop: ShopData, demand: DemandData, row: number, orders: number[]) {
  let shelf = shop.opening.shelf[row]!;
  const coming = [...shop.opening.transit[row]!, ...orders];
  return demand.wanted[row]!.map((wanted, week) => {
    const arrived = coming[week]!;
    const start = shelf + arrived;
    const sold = Math.min(start, wanted);
    shelf = start - sold;
    return { arrived, start, wanted, sold, left: shelf, missed: wanted - sold };
  });
}
