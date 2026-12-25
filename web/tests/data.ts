import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { DemandData, ShopData } from "../src/engine/game";

export const ROOT = join(import.meta.dirname, "..", "..");

const read = <T>(...path: string[]): T => JSON.parse(readFileSync(join(ROOT, ...path), "utf8"));

export const bundledShop = () => read<ShopData>("web", "bundle", "shop.json");
export const bundledDemand = () => read<DemandData>("web", "bundle", "demand.json");

export type View = "none" | "floor" | "all-sales";
export const VIEWS: View[] = ["none", "floor", "all-sales"];

/** What Python's log holds from the first played week on, [row][week]. */
export interface Logged {
  sold: number[][];
  endedEmpty: boolean[][];
  notObserved: boolean[][];
  nothingToSell: boolean[][];
  ordered: number[][];
  shelf: number[][];
  transit: number[][][];
}
export interface Ledger {
  left: number[][];
  lost: number[][];
  cost: number[][];
}
export interface Played {
  log: Logged;
  ledger: Ledger;
}
export interface Planned extends Played {
  forecast: number[][];
  level: number[];
}
export interface Case {
  rows: string[];
  firstWeek: string;
  firstPlayed: string;
  history: ShopData["history"];
  opening: ShopData["opening"];
  wanted: number[][];
  hidden: boolean[][];
  orders: number[][];
  lost: number;
  visitor: Played;
  planners: Record<View, Planned>;
}
export interface Histories {
  histories: Case[];
  hand: Case;
  halves: Case;
  sums: {
    lines: { values: number[]; sum: number; mean: number }[];
    tables: { values: number[][]; down: number[] }[];
  };
}
export interface Game12 {
  lost: number;
  orders: number[][];
  visitor: Played;
  planners: Record<View, Planned>;
  /** What the same planners order and pay for each row in the study's shop, with all 599 rows. */
  amongAll: Record<View, { units: number[]; cost: number[]; level: number[] }>;
}

/** A half year of a page's visitor, played and measured by Python. */
export interface PageGame {
  product: string;
  orders: number[];
  sold: number[];
  left: number;
  missed: number;
  forecast: number[];
  forecasts: number;
  errorBySales: number;
  errorByDemand: number;
}

export const histories = () => read<Histories>("web", ".reference", "histories.json");
export const game12 = () => read<Game12[]>("web", ".reference", "game.json");
export const pageGames = () => read<PageGame[]>("web", ".reference", "page.json");
