/** Another shelf after the game, and the orders of each shelf by themselves. */
import type { Page } from "@playwright/test";

import { bundledShop, bundledStudy } from "../data";
import { byHand } from "../ways";
import {
  bundledDemand,
  DESK,
  ended,
  expect,
  liftFog,
  order,
  packs,
  PHONE,
  playAll,
  serve,
  test,
  watch,
} from "./site";

const shop = bundledShop();
const demand = bundledDemand();
const together = bundledStudy().opened.shelves;
const past = (product: string) => shop.history.sold[shop.rows.indexOf(product)]!.slice(-13);
const sum = (list: number[]) => list.reduce((a, b) => a + b, 0);
const fast = [...shop.rows].sort((a, b) => sum(past(b)) - sum(past(a)));

async function toTheEnd(page: Page, units: number): Promise<void> {
  await page.locator("#units").fill(String(units));
  await page.locator("#rush").click();
  await ended(page);
  await expect(page.locator("#go")).toHaveText("Lift the fog");
  await liftFog(page);
}

test("after the end all twelve shelves are there, the fast ones first, each with its own past", async ({ open }) => {
  const page = await open();
  await expect(page.locator("#others")).toBeHidden(); // whoever plays needs no other shelf yet
  await toTheEnd(page, 8);
  await expect(page.getByRole("heading", { name: "Run another shelf" })).toBeVisible();
  const shelves = await page.locator("#shelves li").evaluateAll((all) =>
    all.map((one) => ({
      says: one.querySelector("b")!.innerText.replace(/\s/g, " "),
      name: one.querySelector("small")!.innerText,
      link: one.querySelector("a")!.getAttribute("href"),
      packs: one.querySelector("path")!.getAttribute("d")!.split("M").length - 1,
      mine: one.querySelector("a")!.getAttribute("aria-current"),
    })),
  );
  expect(shelves).toEqual(
    fast.map((product) => {
      const [store, number] = product.split("-");
      const mean = sum(past(product)) / 13;
      const mine = product === "4-124";
      return {
        says: `${mean < 1 ? "less than one" : `about ${Math.round(mean)}`} a week`,
        name: `product ${number} in store ${store}${mine ? ", you have run it" : ""}`,
        link: mine ? null : `?product=${product}`,
        packs: sum(past(product)), // one for each unit, and nothing about the weeks to come
        mine: mine ? "true" : null,
      };
    }),
  );
  // Another shelf comes first. Whoever runs this one again knows what people will want.
  const choices = await page.locator(".others :is(a[href], button)").evaluateAll((all) => all.map(({ id }) => id));
  expect(choices).toEqual([...Array<string>(11).fill(""), "replay"]);
  await expect(page.locator("#replay + span")).toHaveText(
    "It is the same half year, so you can know what people will want.",
  );
});

for (const [name, viewport] of Object.entries({ "wide page": DESK, phone: PHONE })) {
  test(`whoever has one minute sees all of it on a ${name}: the fog lifting, what was missed, and all shelves together`, async ({
    page,
    open,
  }) => {
    await page.setViewportSize(viewport);
    await open();
    await page.getByRole("button", { name: "No time? Run all 26 weeks with 12." }).click();
    await page.getByRole("button", { name: "Lift the fog" }).click();
    await expect(page.locator(".old")).toHaveCount(1);
    await expect(page.locator("#scene")).toBeInViewport({ ratio: viewport === DESK ? 1 : 0.7 });
    await expect(page.locator(".old")).toHaveCount(0);
    await expect(page.locator("#lead")).toContainText(/\d+ missed sales are in no record/);

    const way = page.getByRole("link", { name: `See all ${together} together` });
    if (viewport === DESK) await expect(way).toBeInViewport({ ratio: 1 });
    await way.click();
    await expect(page.getByRole("heading", { name: `All ${together} shelves` })).toBeInViewport({ ratio: 1 });
    await expect(page.locator("#sums")).toBeInViewport();
    await page.goBack();
    await page.getByRole("link", { name: "run another one" }).click();
    await expect(page.getByRole("heading", { name: "Run another shelf" })).toBeInViewport({ ratio: 1 });
  });
}

test("what the page says of slow shelves is so", async ({ open }) => {
  const page = await open();
  await expect(page.locator("#others + p")).toHaveText(
    "Each of them shows what it sold in the 13 weeks before the game. The fast ones come first. " +
      "On a slow one a week moves a pack or two, or none, so there is less to see.",
  );
  for (const product of fast.filter((one) => sum(past(one)) < 13)) {
    // Hardly a week in thirteen sold three, and none sold more.
    expect(past(product).filter((sold) => sold > 2).length, product).toBeLessThanOrEqual(2);
    expect(Math.max(...past(product)), product).toBeLessThanOrEqual(3);
  }
});

test("each shelf keeps its own orders and its own end, and the back button leads to them", async ({ page }) => {
  await page.setViewportSize(DESK);
  await page.addInitScript(watch);
  const site = await serve();
  await page.goto(site.url);
  await expect(page.locator("#go")).toHaveText("Order 12");
  await toTheEnd(page, 8);
  const [title, address] = [await page.locator("#head").innerText(), page.url()];

  await page.locator("#shelves a", { hasText: "product 39 in store 61" }).click();
  await expect(page).toHaveURL(`${site.url}?product=61-39`);
  await expect(page.locator("#said")).toContainText("In the 13 weeks before you, it sold about 3 a week");
  await expect(page.locator("#main")).not.toHaveClass(/done/);
  // The picture is this shelf's, too: its past, its stock and the usual order, and no week was played.
  const row = shop.rows.indexOf("61-39");
  const weeks = byHand(shop, demand, row, Array<number>(24).fill(3));
  expect(await packs(page, 3)).toEqual([
    { "#2a5a42": weeks[0]!.start },
    { "#2a5a42 dashed": weeks[1]!.arrived },
    { "#0c2419 dashed": 3 },
  ]);
  await playAll(page, [2, 5]);

  await page.goBack();
  await expect(page).toHaveURL(address);
  await expect(page.locator("#main")).toHaveClass(/done/);
  expect(await page.locator("#head").innerText()).toBe(title);
  await page.goForward();
  await expect(page.locator("#said")).toContainText("Week 2:");
  await expect(page.locator("#go")).toHaveText("Order 5");

  // The opening shelf by its name is the same shelf.
  await page.goto(`${site.url}?product=4-124`);
  await expect(page.locator("#main")).toHaveClass(/done/);
  expect(await page.locator("#head").innerText()).toBe(title);
  // To run it again changes no other shelf.
  await page.locator("#replay").click();
  await expect(page.locator("#ask")).toContainText("Order for week 3");
  await order(page, 1);
  await page.goto(`${site.url}?product=61-39`);
  await expect(page.locator("#facts dd").first()).toHaveText(String(weeksOf([2, 5])[1]!.left));
  await page.goto(site.url);
  await expect(page.locator("#said")).toContainText("Your shelf is as you left it. Week 1:");
  site.close();

  function weeksOf(orders: number[]) {
    return byHand(shop, demand, row, [...orders, ...Array<number>(22).fill(0)]);
  }
});
