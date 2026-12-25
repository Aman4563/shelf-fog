/**
 * One visitor's half year. They order one of the shop's 12 products, the other eleven get their past
 * average. Until the last week was played, it gives out the visitor's own shop log and nothing else.
 */
import {
  createGame,
  type DemandData,
  type Ledger,
  type ShopData,
} from "../engine/game";
import { newPlanner, planOrder } from "../engine/planner";
import type { Bill, Ending, ShelfLog } from "./messages";
import { openingRow, pastAverage, soldBefore } from "./products";

export interface HalfYear {
  readonly over: boolean;
  /** Order for the visitor's product, and play the coming week. */
  play(units: number): void;
  log(): ShelfLog;
  /** Refused until the last week was played. */
  ending(): Ending;
}

const total = (values: readonly number[]) => values.reduce((a, b) => a + b, 0);

export function createHalfYear(
  shop: ShopData,
  demand: DemandData,
  product: string | null,
): HalfYear {
  const named = shop.rows.indexOf(product ?? "");
  const row = named < 0 ? openingRow(shop) : named;
  const averages = shop.rows.map((_, i) => pastAverage(shop, i));

  // One game for each price of a missed sale. The visitor's shop is the same in all of them. The
  // planners aim at another share of empty shelves for each price, so each price has its own run.
  const { lostSaleCosts, startLevel, targets, window } = shop.settings;
  const games = lostSaleCosts.map((cost) => createGame(shop, demand, cost));
  const game = games[0]!;

  // Reads the visitor's record and forecasts from it. Its orders reach no shop, so the level and
  // the target don't matter.
  const target = targets[String(lostSaleCosts[0])]!;
  let reader = newPlanner("none", { window, startLevel, target });

  const bill = ({ ledger }: { ledger: Ledger }): Bill => ({
    left: total(ledger.left[row]!),
    missed: total(ledger.lost[row]!),
  });

  return {
    get over() {
      return game.over;
    },
    play(units) {
      if (game.over) throw new Error("the half year is over");
      reader = planOrder(reader, game.log()).planner;
      const order = averages.map((average, i) => (i === row ? units : average));
      for (const one of games) one.order(order);
    },
    log() {
      const log = game.log();
      const played = <T>(part: readonly (readonly T[])[]): T[] => part[row]!.slice(log.since);
      return {
        product: shop.rows[row]!,
        weeks: game.weeks,
        before: soldBefore(shop, row),
        sold: played(log.sold),
        endedEmpty: played(log.endedEmpty),
        nothingToSell: played(log.nothingToSell),
        ordered: played(log.ordered),
        shelf: played(log.shelf),
        transit: played(log.transit).map(([next, later]) => [next, later]),
      };
    },
    ending() {
      const results = games.map((one) => one.result());
      return {
        wanted: results[0]!.wanted[row]!,
        forecast: reader.issued.map((units) => units[row]!),
        bills: results.map(({ visitor, planners }, i) => ({
          lostSale: lostSaleCosts[i]!,
          you: bill(visitor),
          none: bill(planners.none),
          floor: bill(planners.floor),
          "all-sales": bill(planners["all-sales"]),
        })),
      };
    },
  };
}
