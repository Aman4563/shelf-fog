/** What the 12 products sold before the game, and which of them the page opens with. */
import type { ShopData } from "../engine/game";
import { mean, wholeUnits } from "../engine/numbers";

/** As many weeks as the study's opening stock looks back. */
const WEEKS_BEFORE = 13;

/** What a row sold in each of the last 13 weeks before the game. All of them have a record. */
export const soldBefore = (shop: ShopData, row: number): number[] =>
  shop.history.sold[row]!.slice(-WEEKS_BEFORE);

export const pastAverage = (shop: ShopData, row: number): number =>
  wholeUnits(mean(soldBefore(shop, row)));

/** The middle one of the three that sold fastest before the game. */
export function openingRow(shop: ShopData): number {
  const speed = shop.rows.map((_, row) => mean(soldBefore(shop, row)));
  return shop.rows.map((_, row) => row).sort((a, b) => speed[b]! - speed[a]!)[1]!;
}
