/** The real page at its end: every sentence and number, for every product and way to play. */
import type { Page } from "@playwright/test";
import { existsSync } from "node:fs";
import { join } from "node:path";

import { findings } from "../../findings";
import { audit, facts, type Facts, type Shown } from "../auditor";
import { bundledShop, bundledStudy, ROOT } from "../data";
import { WAYS } from "../ways";
import { built, bundledDemand, expect, liftFog, playAll, test } from "./site";

const shop = bundledShop();
const demand = bundledDemand();
const PRICES = shop.settings.lostSaleCosts;
const CODE = "https://github.com/Aman4563/shelf-fog";
const button = (page: Page, price: number) =>
  page.getByRole("radio", { name: `€${(price / 10).toFixed(2)}` });

/** Reads what a visitor can read. */
async function read(page: Page): Promise<Shown> {
  const text = async (id: string) => {
    await expect(page.locator(id)).toBeVisible(); // a hidden part has a text too, but no reader
    return page.locator(id).innerText();
  };
  const prices: Shown["prices"] = {};
  for (const price of PRICES) {
    await button(page, price).check();
    const won = page.locator("#won");
    prices[price] = {
      answer: await text("#answer"),
      won: (await won.isVisible()) ? await won.innerText() : "",
      everywhere: {
        title: await text("#all"),
        text: await text("#luck"),
        rows: await page.locator("#sums li").evaluateAll((rows) =>
          rows.map((row) => ({
            who: row.querySelector(".who")!.firstChild!.textContent!,
            cost: row.querySelector("b")!.textContent!,
          })),
        ),
      },
      season: await text("#season"),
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

/** Lengths of bars that aren't those of their numbers. All bars of a picture have one scale. */
async function wrongBars(page: Page, f: Facts): Promise<string[]> {
  const wrong: string[] = [];
  const fits = (what: string, long: number, right: number) => {
    // A bar for next to nothing is drawn a good pixel tall, or nobody would see it.
    if (Math.abs(long - right) > 1.5) wrong.push(`${what}: ${long} px instead of ${right}`);
  };

  // What was paid: the longest bar of all prices is as long as the picture is wide.
  const most = Math.max(...PRICES.flatMap((price) => Object.values(f.costs[price]!).map(({ all }) => all)));
  for (const price of PRICES) {
    await button(page, price).check();
    const bars = await page.locator("#bars .bar").evaluateAll((all) =>
      all.map((bar) => [bar, ...bar.children].map((part) => part.getBoundingClientRect().width)),
    );
    Object.values(f.costs[price]!).forEach(({ left, missed }, i) => {
      const [whole, held, lost] = bars[i]!;
      fits(`stock left over at ${price}, bar ${i}`, held!, (whole! * left) / most);
      fits(`missed sales at ${price}, bar ${i}`, lost!, (whole! * missed) / most);
    });
  }

  // How far the forecasts were off: bars go up from the forecast, or down. The key names what is there.
  const signs = {
    "#hatched": f.forecasts.some((one) => one.dark),
    "#orange": f.forecasts.some(({ forecast, sold, wanted }) => wanted > Math.max(sold, forecast)),
  };
  for (const [id, there] of Object.entries(signs)) {
    if ((await page.locator(id).isVisible()) !== there) wrong.push(`${id} in the key, there: ${there}`);
  }
  const offs = f.forecasts.map(({ forecast, sold, wanted }) => [sold - forecast, wanted - forecast]);
  const [high, low] = [Math.max(1, ...offs.flat()), Math.min(-1, ...offs.flat())];
  for (const [id, by] of [["bysales", 0], ["bydemand", 1]] as const) {
    const { tall, zero, bars, mist } = await page.locator(`#${id}`).evaluate((svg) => {
      const top = svg.getBoundingClientRect().top;
      const place = (part: Element) => {
        const box = part.getBoundingClientRect();
        return { kind: part.getAttribute("class") ?? part.getAttribute("fill")!, x: box.x, up: box.top - top, down: box.bottom - top };
      };
      const parts = [...svg.children].filter(({ tagName }) => tagName === "rect").map(place);
      const [line] = parts.splice(-1);
      const middles = Object.values(Object.groupBy(parts.filter(({ kind }) => kind !== "url(#mist)"), ({ x }) => Math.round(x)));
      return {
        tall: svg.getBoundingClientRect().height,
        zero: line!.up,
        bars: middles as { kind: string; up: number; down: number }[][],
        mist: parts.filter(({ kind }) => kind === "url(#mist)").length,
      };
    });
    // In the report, fog lies above each forecast with a week that ended empty.
    const dark = f.forecasts.filter((one) => one.dark).length;
    if (mist !== (by === 0 ? dark : 0)) wrong.push(`${id}: ${mist} bars with fog instead of ${dark}`);
    const unit = tall / (high - low);
    fits(`${id}, the line of the forecast`, zero, high * unit);
    offs.forEach((off, k) => {
      const parts = bars[k]!;
      const [up, down] = [Math.min(...parts.map((one) => one.up)), Math.max(...parts.map((one) => one.down))];
      fits(`${id}, top of bar ${k + 1}`, up, zero - Math.max(off[by]!, 0) * unit);
      fits(`${id}, foot of bar ${k + 1}`, down, zero - Math.min(off[by]!, 0) * unit);
      if (by === 0) return;
      // Whatever is above the forecast and wasn't sold is striped.
      const missed = parts.find(({ kind }) => kind === "url(#missed)");
      const [sold, wanted] = off as [number, number];
      if (!!missed !== (wanted > 0 && wanted > sold)) wrong.push(`${id}, bar ${k + 1}: stripes`);
      const came = parts.find(({ kind }) => kind === "came");
      if (missed && sold > 0) fits(`${id}, sold part of bar ${k + 1}`, came!.up, zero - sold * unit);
    });
  }
  return wrong;
}

shop.rows.forEach((product, row) => {
  test(`everything said at the end about ${product} is true`, async ({ open }) => {
    test.setTimeout(120_000);
    const page = await open(`?product=${product}`);
    await page.emulateMedia({ reducedMotion: "reduce" }); // bars reach their length at once
    for (const [name, way] of Object.entries(WAYS)) {
      const orders = way(shop, row);
      await playAll(page, orders);
      await liftFog(page);
      const f = facts(shop, demand, row, orders);
      expect(audit(await read(page), f), name).toEqual([]);
      expect(await wrongBars(page, f), name).toEqual([]);
      const table = await page
        .locator("#forecasts tr")
        .evaluateAll((rows) => rows.map((one) => [...one.children].map((cell) => cell.textContent)));
      expect(table, name).toEqual(
        f.forecasts.map(({ forecast, sold, wanted }, k) => [
          `${k + 1} to ${k + 3}`,
          forecast.toFixed(1),
          String(sold),
          String(wanted),
        ]),
      );
      const [store, number] = product.split("-");
      await expect(page.locator("#shelf")).toHaveText(
        `This shelf: product ${number} in store ${store}, from the week of 17 October 2022 to that of 10 April 2023.`,
      );
      await page.locator("#replay").click();
      await expect(page.locator("#ask")).toContainText("Order for week 3");
    }
  });
});

test("the sentences that never change fit the data file", async ({ open }) => {
  const page = await open();
  const { settings, rows, weeksPlayed } = shop;
  const text = (await page.locator("body").evaluate((body) => body.textContent!)).replace(/\s+/g, " ");
  const euro = (tenths: number) => `€${(tenths / 10).toFixed(2)}`.replace(/\.00$/, "");
  expect(text).toContain(`A pack left over costs ${euro(settings.holdCost)} a week.`);
  expect(text).toContain(`A missed sale costs ${euro(PRICES[0]!)}, but nobody`);
  expect(text).toContain(`A pack left over costs ${euro(settings.holdCost)} a week, a missed sale ${euro(PRICES[0]!)}.`);
  expect([rows.length, weeksPlayed]).toEqual([12, 26]);
  expect(text).toContain("The orders are the same at every price, yours and the planners’.");
  expect(text).toContain("the weekly sales of twelve products");
  // The answers are the same at every price for some products, so the heading must not promise otherwise.
  await expect(page.locator("#matter")).toHaveText("Does it matter what the record hides?");
  expect(text).toContain("Each week a forecast was made from your record and last year’s season:");
  const { shelves } = bundledStudy();
  expect(text).toContain(
    `The planners knew last year’s season from all ${shelves} shelves of the study, which you didn’t, and expected it again.`,
  );
  expect(text).toContain("Run this shelf for half a year.");
  // Whoever runs the shelf again has seen this half year. Both ways to do that say so.
  await expect(page.locator("#afresh")).toHaveAccessibleDescription("the same half year");
  await expect(page.locator("#replay + span")).toHaveText(
    "It is the same half year, so you can know what people will want.",
  );
  // The licence asks for this: what was changed, for each file with real sales in it.
  for (const file of ["shop.json", "study.json"]) {
    expect(text).toContain(JSON.parse(built(file)).about.changes);
  }
});

test("the page shows what the study has published, with a way to all of it", async ({ open }) => {
  const page = await open();
  const published = findings(ROOT); // tests/findings.spec.ts holds these to the study's files
  await expect(page.locator(".study h3")).toHaveText(published.map(({ question }) => question));
  for (const { question, answer, link } of published) {
    const said = page.locator(".study h3", { hasText: question }).locator("+ p");
    await expect(said).toBeVisible();
    expect(await said.innerText()).toBe(`${answer} The rule and the whole result`);
    await expect(said.getByRole("link")).toHaveAttribute("href", `${CODE}/blob/main/${link}`);
  }
});

test("each link into the code leads to a file that is there", async ({ open }) => {
  const page = await open();
  const links = await page
    .locator(`a[href^="${CODE}"]`)
    .evaluateAll((all) => all.map((one) => (one as HTMLAnchorElement).href));
  expect(links.length).toBeGreaterThan(3);
  for (const link of links) {
    const [, file = ""] = link.slice(CODE.length).match(/^(?:\/blob\/main\/([^#]+))?$/) ?? [, "not a file"];
    expect(existsSync(join(ROOT, file)), link).toBe(true);
  }
});
