/**
 * Keeps the worker running. Every question holds all orders so far, so when a worker stops, as it may
 * in a tab that slept, a new one plays them again and goes on.
 */
import type { Answer, Ask, Played } from "./messages";

/** What went wrong, for the sentence on the page. */
export type Trouble = "no worker" | "no data" | "no answer";

export interface Keeper {
  /** The log after these orders. With `lift`, the end too. Rejects with a `Trouble`. */
  ask(orders: number[], lift?: boolean): Promise<Played>;
}

/** A worker that has answered before does so within moments. The files of a new one may take longer. */
const PATIENCE = { fresh: 10_000, known: 3_000 };

export function createKeeper(product: string | null): Keeper {
  let worker: Worker | null = null;
  let known = false;
  let id = 0;

  function stop(): void {
    worker?.terminate();
    worker = null;
    known = false;
  }

  function once(orders: number[], lift: boolean) {
    const ask: Ask = { id: ++id, product, orders, lift };
    return new Promise<Played>((resolve, reject) => {
      const fail = (trouble: Trouble) => {
        clearTimeout(timer);
        stop();
        reject(trouble);
      };
      const timer = setTimeout(() => fail("no answer"), known ? PATIENCE.known : PATIENCE.fresh);
      try {
        worker ??= new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
      } catch {
        fail("no worker");
        return;
      }
      worker.onerror = () => fail("no worker");
      worker.onmessage = ({ data }: MessageEvent<Answer>) => {
        if (data.id !== ask.id) return;
        if ("trouble" in data) {
          fail("no data");
          return;
        }
        clearTimeout(timer);
        known = true;
        resolve(data);
      };
      worker.postMessage(ask);
    });
  }

  return {
    // Whatever went wrong, a fresh worker gets one more try before the visitor hears of it.
    ask: (orders, lift = false) => once(orders, lift).catch(() => once(orders, lift)),
  };
}
