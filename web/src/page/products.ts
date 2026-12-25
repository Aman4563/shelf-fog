/** What the 12 products sold before the game, which of them the page opens with, and one by itself. */
import type { DemandData, ShopData } from "../engine/game";
import { mean } from "../engine/numbers";

/** As many weeks as the study's opening stock looks back. */
const WEEKS_BEFORE = 13;

/** What a row sold in each of the last 13 weeks before the game. All of them have a record. */
export const soldBefore = (shop: ShopData, row: number): number[] =>
  shop.history.sold[row]!.slice(-WEEKS_BEFORE);

/** The middle one of the three that sold fastest before the game. */
export function openingRow(shop: ShopData): number {
  const speed = shop.rows.map((_, row) => mean(soldBefore(shop, row)));
  return shop.rows.map((_, row) => row).sort((a, b) => speed[b]! - speed[a]!)[1]!;
}

/** A shop with this one shelf, and what people wanted from it. */
export function oneShelf(shop: ShopData, demand: DemandData, row: number): [ShopData, DemandData] {
  const { history, opening } = shop;
  const only = <T>(rows: readonly T[]): T[] => [rows[row]!];
  const shelf = {
    ...shop,
    rows: only(shop.rows),
    history: { sold: only(history.sold), notObserved: only(history.notObserved) },
    opening: { shelf: only(opening.shelf), transit: only(opening.transit) },
  };
  return [shelf, { wanted: only(demand.wanted) }];
}
