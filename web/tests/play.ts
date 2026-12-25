import { createGame, type DemandData, type Result, type ShopData } from "../src/engine/game";
import type { ShopLog } from "../src/engine/log";
import { bundledShop, type Case, type Logged } from "./data";

/** Play a whole game with a list of orders, [row][week]. */
export function playAll(
  shop: ShopData,
  demand: DemandData,
  lost: number,
  orders: number[][],
): Result {
  const game = createGame(shop, demand, lost);
  while (!game.over) game.order(orders.map((row) => row[game.week]!));
  return game.result();
}

/** A made-up shop of the reference, with the study's settings from the data file. */
export function playCase(found: Case): Result {
  const { rows, firstWeek, firstPlayed, history, opening, wanted, hidden, orders } = found;
  const shop: ShopData = {
    rows,
    firstWeek,
    firstPlayed,
    history,
    opening,
    weeksPlayed: wanted[0]!.length,
    settings: bundledShop().settings,
  };
  return playAll(shop, { wanted, notObserved: hidden }, found.lost, orders);
}

export function logged(log: ShopLog): Logged {
  const cut = <T>(part: readonly (readonly T[])[]): T[][] => part.map((row) => row.slice(log.since));
  return {
    sold: cut(log.sold),
    endedEmpty: cut(log.endedEmpty),
    notObserved: cut(log.notObserved),
    nothingToSell: cut(log.nothingToSell),
    ordered: cut(log.ordered),
    shelf: cut(log.shelf),
    transit: log.transit.map((row) => row.slice(log.since).map((pair) => [...pair])),
  };
}
