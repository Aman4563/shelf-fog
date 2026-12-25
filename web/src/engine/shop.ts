/**
 * The simulated shop, under the rules of the VN2 competition. It holds what people really wanted, so
 * the planners don't import it. It hands out what a shop log holds, and the true account only once
 * the last week was played.
 */
import type { Observed, Stock } from "./log";
import { MOST_UNITS } from "./numbers";

export interface ShopSetup {
  /** What people want, [row][week]. */
  wanted: readonly (readonly number[])[];
  /** Weeks without a usable record: deliveries arrive, but nothing is sold or charged. */
  notObserved?: readonly (readonly boolean[])[];
  stock: Stock;
  /** Per unit left on the shelf, and per sale lost, in tenths of a euro. */
  holdCost: number;
  lostSaleCost: number;
}

/** What really happened, [row][week]. Costs are tenths of a euro. */
export interface Ledger {
  left: number[][];
  lost: number[][];
  cost: number[][];
}

export interface Shop {
  readonly periodsLeft: number;
  stock(): Stock;
  /** Play the next week. The order is placed before it and arrives two weeks later. */
  step(order: readonly number[]): Observed;
  ledger(): Ledger;
}

export function checkUnits(what: string, values: readonly number[], rows: number): void {
  const whole = (n: number) => Number.isInteger(n) && n >= 0 && n <= MOST_UNITS;
  if (values.length !== rows || !values.every(whole)) {
    throw new Error(`${what}: expected ${rows} whole numbers, 0 or more`);
  }
}

export function createShop(setup: ShopSetup): Shop {
  const wanted = setup.wanted.map((row) => [...row]);
  const rows = wanted.length;
  const weeks = wanted[0]!.length;
  const hidden = wanted.map((row, i) => row.map((_, week) => !!setup.notObserved?.[i]?.[week]));
  const { holdCost, lostSaleCost } = setup;
  checkUnits("shelf", setup.stock.shelf, rows);
  const onTheWay = setup.stock.transit;
  if (onTheWay.some((pair) => pair.length !== 2)) throw new Error("transit: expected two weeks");
  for (const week of [0, 1] as const) {
    checkUnits(
      "transit",
      onTheWay.map((pair) => pair[week]),
      rows,
    );
  }
  const shelf = [...setup.stock.shelf];
  const transit = setup.stock.transit.map(([next, later]): [number, number] => [next, later]);
  const ledger: Ledger = { left: [], lost: [], cost: [] };
  for (const part of Object.values(ledger)) for (let i = 0; i < rows; i++) part.push([]);
  let now = 0;

  return {
    get periodsLeft() {
      return weeks - now;
    },
    stock: () => ({
      shelf: [...shelf],
      transit: transit.map(([next, later]): [number, number] => [next, later]),
    }),
    step(order) {
      if (now === weeks) throw new Error("no week left to play");
      checkUnits("order", order, rows);
      const seen = {
        sold: [] as number[],
        endedEmpty: [] as boolean[],
        notObserved: [] as boolean[],
        nothingToSell: [] as boolean[],
      };
      for (let i = 0; i < rows; i++) {
        const unknown = hidden[i]![now]!;
        const demand = unknown ? 0 : wanted[i]![now]!;
        const start = shelf[i]! + transit[i]![0];
        const sold = Math.min(start, demand);
        const left = start - sold;
        const lost = demand - sold;
        seen.sold.push(sold);
        seen.endedEmpty.push(!unknown && left === 0);
        seen.notObserved.push(unknown);
        seen.nothingToSell.push(!unknown && start === 0);
        shelf[i] = left;
        transit[i] = [transit[i]![1], order[i]!];
        ledger.left[i]!.push(left);
        ledger.lost[i]!.push(lost);
        ledger.cost[i]!.push(unknown ? 0 : holdCost * left + lostSaleCost * lost);
      }
      now++;
      return seen;
    },
    ledger() {
      if (now < weeks) throw new Error("the game isn't over: the account stays closed");
      return structuredClone(ledger);
    },
  };
}
