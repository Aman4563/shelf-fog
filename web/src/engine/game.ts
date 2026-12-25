/**
 * The game: the visitor's shop, and the same shop run by three planners. All four start alike, on
 * the same morning, with the same stock and the same real history. The visitor's own planner is a
 * list of orders.
 *
 * Until the last week was played, a game gives out the visitor's shop log and nothing else: no
 * demand, no cost and nothing of the planners, whose orders and stock would tell of the demand.
 */
import { append, openLog, type History, type Observed, type ShopLog } from "./log";
import { newPlanner, planOrder, type Planner, type Shared, type View } from "./planner";
import { createShop, type Ledger, type Shop } from "./shop";

export type { Ledger } from "./shop";
export type { Shared, View } from "./planner";

/** `web/bundle/shop.json`, without what it says about its source. */
export interface ShopData {
  rows: string[];
  firstWeek: string;
  firstPlayed: string;
  weeksPlayed: number;
  history: History;
  opening: { shelf: number[]; transit: number[][] };
  settings: {
    window: number;
    startLevel: number;
    holdCost: number;
    lostSaleCosts: number[];
    /** By the cost of a lost sale. */
    targets: Record<string, number>;
  };
}

/** `web/bundle/demand.json`: what was wanted in the played weeks, [row][week]. */
export interface DemandData {
  wanted: number[][];
  notObserved?: boolean[][];
}

export interface Played {
  log: ShopLog;
  ledger: Ledger;
}

export interface Planned extends Played {
  /** The forecast behind each order, [row][week]: units over three weeks. */
  forecast: number[][];
  /** The level of each order. */
  level: number[];
}

export interface Result {
  wanted: number[][];
  visitor: Played;
  planners: Record<View, Planned>;
}

export interface Game {
  /** Weeks played so far. */
  readonly week: number;
  readonly weeks: number;
  readonly over: boolean;
  /** The visitor's shop log: a copy. */
  log(): ShopLog;
  /** Order for each row, and play the coming week. */
  order(units: readonly number[]): void;
  /** Lifts the fog. Refused until the last week was played. */
  result(): Result;
}

interface Run {
  shop: Shop;
  log: ShopLog;
}

/** With `shared`, the planners run these shelves as a part of a larger shop. */
export function createGame(
  data: ShopData,
  demand: DemandData,
  lostSaleCost: number,
  shared?: Record<View, Shared>,
): Game {
  const { settings } = data;
  const target = settings.targets[String(lostSaleCost)];
  if (!settings.lostSaleCosts.includes(lostSaleCost) || target === undefined) {
    throw new Error(`no settings for a lost sale at ${lostSaleCost}`);
  }
  const weeks = data.weeksPlayed;
  if (demand.wanted.some((row) => row.length !== weeks)) throw new Error("demand: wrong weeks");
  const stock = {
    shelf: data.opening.shelf,
    transit: data.opening.transit.map(([next, later]): [number, number] => [next!, later!]),
  };
  const open = (): Run => ({
    shop: createShop({
      wanted: demand.wanted,
      notObserved: demand.notObserved,
      stock,
      holdCost: settings.holdCost,
      lostSaleCost,
    }),
    log: openLog(data.rows, data.firstWeek, data.history, stock),
  });
  const play = (run: Run, order: readonly number[], shown?: (seen: Observed) => Observed) => {
    const seen = run.shop.step(order);
    run.log = append(run.log, order, shown ? shown(seen) : seen, run.shop.stock());
  };

  const visitor = open();
  const arm = (view: View) => ({
    run: open(),
    planner: newPlanner(
      view,
      { window: settings.window, startLevel: settings.startLevel, target },
      shared?.[view],
    ) as Planner,
  });
  const planners = { none: arm("none"), floor: arm("floor"), "all-sales": arm("all-sales") };
  const wanted = demand.wanted.map((row) => [...row]);
  let week = 0;

  return {
    get week() {
      return week;
    },
    get weeks() {
      return weeks;
    },
    get over() {
      return week === weeks;
    },
    log: () => structuredClone(visitor.log),
    order(units) {
      if (week === weeks) throw new Error("the game is over");
      // The visitor's shop refuses a bad order before anything has changed.
      play(visitor, [...units]);
      for (const [view, one] of Object.entries(planners)) {
        const { order, planner } = planOrder(one.planner, one.run.log);
        one.planner = planner;
        // The yardstick's log holds all that was wanted, in the place of what it sold.
        const all = (seen: Observed): Observed => ({
          ...seen,
          sold: seen.sold.map((n, i) => (seen.notObserved[i] ? 0 : wanted[i]![week]!)),
        });
        play(one.run, order, view === "all-sales" ? all : undefined);
      }
      week++;
    },
    result() {
      if (week < weeks) throw new Error("the game isn't over: the fog stays");
      const done = (run: Run): Played => ({
        log: structuredClone(run.log),
        ledger: run.shop.ledger(),
      });
      const planned = ({ run, planner }: (typeof planners)["none"]): Planned => ({
        ...done(run),
        forecast: run.log.rows.map((_, i) => planner.issued.map((total) => total[i]!)),
        level: [...planner.levels],
      });
      return {
        wanted: wanted.map((row) => [...row]),
        visitor: done(visitor),
        planners: {
          none: planned(planners.none),
          floor: planned(planners.floor),
          "all-sales": planned(planners["all-sales"]),
        },
      };
    },
  };
}
