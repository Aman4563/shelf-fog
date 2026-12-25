/**
 * One visitor's half year with one shelf. Until the last week was played, it gives out the visitor's own
 * shop log and nothing else.
 */
import { createGame, type DemandData, type Ledger, type ShopData } from "../engine/game";
import { newPlanner, planOrder } from "../engine/planner";
import type { Bill, Ending, ShelfLog } from "./messages";
import { allShelves, oneShelf, openingRow, soldBefore } from "./products";
import { learned, type StudyData } from "./study";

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
  study: StudyData,
  product: string | null,
): HalfYear {
  const named = shop.rows.indexOf(product ?? "");
  const row = named < 0 ? openingRow(shop) : named;
  const known = learned(shop, study);

  // The planners order the same at each price of a missed sale, so one game does for all of them.
  const { lostSaleCosts, startLevel, targets, window } = shop.settings;
  const price = lostSaleCosts[0]!;
  const game = createGame(...oneShelf(shop, demand, row), price, known);

  // Reads the visitor's record and forecasts from it. It believes the record, so it expects the season
  // of the planner that does. Its orders reach no shop, so the level and the target don't matter.
  const target = targets[String(price)]!;
  let reader = newPlanner("none", { window, startLevel, target }, known.none);

  const bill = ({ ledger }: { ledger: Ledger }): Bill => ({
    left: total(ledger.left[0]!),
    missed: total(ledger.lost[0]!),
  });

  return {
    get over() {
      return game.over;
    },
    play(units) {
      if (game.over) throw new Error("the half year is over");
      reader = planOrder(reader, game.log()).planner;
      game.order([units]);
    },
    log() {
      const log = game.log();
      const played = <T>(part: readonly (readonly T[])[]): T[] => part[0]!.slice(log.since);
      return {
        product: log.rows[0]!,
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
      const { wanted, visitor, planners } = game.result();
      return {
        wanted: wanted[0]!,
        forecast: reader.issued.map((units) => units[0]!),
        bills: {
          you: bill(visitor),
          none: bill(planners.none),
          floor: bill(planners.floor),
          "all-sales": bill(planners["all-sales"]),
        },
        withoutSeason: study.withoutSeason[shop.rows[row]!]!,
        opened: study.opened,
        shelves: allShelves(shop),
      };
    },
  };
}
