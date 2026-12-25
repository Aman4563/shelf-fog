/** One week of the visitor and all planners, in a browser whose processor is slowed 4 times. */
import { expect, test } from "@playwright/test";
import { join } from "node:path";
import { build } from "vite";

import { bundledDemand, bundledShop, ROOT } from "./data";

test("a week takes under 100 ms", async ({ page }) => {
  const built = await build({
    configFile: false,
    logLevel: "silent",
    build: {
      write: false,
      lib: { entry: join(ROOT, "web/src/engine/game.ts"), formats: ["iife"], name: "engine" },
    },
  });
  const code = [built].flat().flatMap((part) => ("output" in part ? part.output : []))[0]!;
  await page.addScriptTag({ content: (code as { code: string }).code });
  const devtools = await page.context().newCDPSession(page);
  await devtools.send("Emulation.setCPUThrottlingRate", { rate: 4 });

  const times = await page.evaluate(
    ([shop, demand]) => {
      const { engine } = window as unknown as {
        engine: typeof import("../src/engine/game");
      };
      const game = engine.createGame(shop, demand, 10);
      const found: number[] = [];
      while (!game.over) {
        const before = performance.now();
        game.order(shop.rows.map(() => 3));
        game.log();
        found.push(performance.now() - before);
      }
      return found;
    },
    [bundledShop(), bundledDemand()] as const,
  );

  console.log(`slowest week ${Math.max(...times).toFixed(1)} ms of ${times.length}`);
  expect(times).toHaveLength(26);
  expect(Math.max(...times)).toBeLessThan(100);
});
