/** What the page and its worker say to each other. */
import type { View } from "../engine/game";

/** One product's row of the visitor's shop log. Weeks count from the first played one. */
export interface ShelfLog {
  product: string;
  /** How many weeks the game has. */
  weeks: number;
  /** Sold in the 13 weeks before the game. */
  before: number[];
  sold: number[];
  endedEmpty: boolean[];
  nothingToSell: boolean[];
  ordered: number[];
  /** Left on the shelf on each morning, before the delivery. This morning is there too. */
  shelf: number[];
  /** On each morning: what arrives on it, and what arrives a week later. */
  transit: [number, number][];
}

/** Units, summed over the half year: left on the shelf at the end of each week, and missed sales. */
export interface Bill {
  left: number;
  missed: number;
}

/** What nobody in the shop could know. It is only given out after the last week. */
export interface Ending {
  wanted: number[];
  /** Made each week from the visitor's record, for three weeks together. */
  forecast: number[];
  /** For each price of a missed sale, in tenths of a euro. */
  bills: ({ lostSale: number; you: Bill } & Record<View, Bill>)[];
}

/** The page always sends all orders so far. So a new worker can go on where another one stopped. */
export interface Ask {
  id: number;
  product: string | null;
  orders: number[];
  /** Lift the fog. Refused until the last week was played. */
  lift: boolean;
}

/** The log after these orders. The ending is only there if the page has lifted the fog. */
export interface Played {
  log: ShelfLog;
  ending: Ending | null;
}

export type Reply = Played | { trouble: string };
export type Answer = Reply & { id: number };
