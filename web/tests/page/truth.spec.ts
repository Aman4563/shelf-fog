/** The real page at its end: every sentence and number, for every product and way to play. */
import type { Page } from "@playwright/test";

import { audit, facts, type Shown } from "../auditor";
import { bundledShop } from "../data";
import { WAYS } from "../ways";
import { bundledDemand, expect, liftFog, playAll, test } from "./site";

const shop = bundledShop();
const demand = bundledDemand();

/** Reads what a visitor can read. */
async function read(page: Page): Promise<Shown> {
  const text = (id: string) => page.locator(id).innerText();
  const prices: Shown["prices"] = {};
  for (const price of shop.settings.lostSaleCosts) {
    await page.getByRole("radio", { name: `€${(price / 10).toFixed(2)}` }).check();
    prices[price] = {
      answer: await text("#answer"),
      bars: await page.locator("#bars li").evaluateAll((rows) =>
        rows.map((row) => ({
          who: row.querySelector(".who")!.firstChild!.textContent!,
          cost: row.querySelector("b")!.textContent!,
          parts: row.querySelector(".unseen")!.textContent!,
        })),
      ),
    };
  }
  return {
    outcome: [await text("#head"), await text("#lead"), await text("#limit")].join(" "),
    reported: await text("#reported"),
    real: await text("#real"),
    verdict: await text("#verdict"),
    prices,
  };
}

shop.rows.forEach((product, row) => {
  test(`everything said at the end about ${product} is true`, async ({ open }) => {
    test.setTimeout(120_000);
    const page = await open(`?product=${product}`);
    for (const [name, way] of Object.entries(WAYS)) {
      const orders = way(shop, row);
      await playAll(page, orders);
      await liftFog(page);
      expect(audit(await read(page), facts(shop, demand, row, orders)), name).toEqual([]);
      const [store, number] = product.split("-");
      await expect(page.locator("#shelf")).toHaveText(
        `This shelf: product ${number} in store ${store}, from the week of 17 October 2022 to that of 10 April 2023.`,
      );
      await page.locator("#replay").click();
      await expect(page.locator("#ask")).toContainText("Order for week 3");
    }
  });
});
