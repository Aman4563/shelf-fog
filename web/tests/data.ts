import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { DemandData, ShopData } from "../src/engine/game";
import type { StudyData } from "../src/page/study";

export const ROOT = join(import.meta.dirname, "..", "..");

const read = <T>(...path: string[]): T => JSON.parse(readFileSync(join(ROOT, ...path), "utf8"));

export const bundledShop = () => read<ShopData>("web", "bundle", "shop.json");
export const bundledDemand = () => read<DemandData>("web", "bundle", "demand.json");
export const bundledStudy = () => read<StudyData>("web", "bundle", "study.json");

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
  /**
   * What the same planners do with these rows in a shop of all 599, opened on the same day. With the
   * season factors that each of them worked out on each morning, [morning][week number].
   */
  amongAll: Record<View, Planned & { season: number[][] }>;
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
