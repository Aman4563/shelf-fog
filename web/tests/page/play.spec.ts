/** Playing the half year, in every way the page offers. */
import type { Page } from "@playwright/test";

import { bundledShop } from "../data";
import { byHand, WAYS } from "../ways";
import { bundledDemand, expect, liftFog, order, PHONE, playAll, rest, test } from "./site";

const shop = bundledShop();
const demand = bundledDemand();
const ROW = shop.rows.indexOf("4-124");
const focused = (page: Page) => page.evaluate(() => document.activeElement?.id);
/** What the page says of a week. As a status, it is read out to whoever can't see it. */
const said = (page: Page) => page.getByRole("status").and(page.locator("#said"));

test("the whole half year with a keyboard alone", async ({ open, browserName }) => {
  const page = await open();
  // On a Mac, Safari goes to text fields only, unless the Option key is down or a setting says so.
  const tab = browserName === "webkit" && process.platform === "darwin" ? "Alt+Tab" : "Tab";
  const tabTo = async (id: string) => {
    for (let i = 0; i < 30; i++) {
      await page.keyboard.press(tab);
      if ((await focused(page)) === id) return;
    }
    throw new Error(`no way to ${id} with the Tab key`);
  };
  await expect(page.locator("#units")).toHaveValue("12");
  await tabTo("units");
  await page.keyboard.press("ArrowUp");
  await expect(page.locator("#go")).toHaveText("Order 13");
  await page.keyboard.press("Enter");
  await expect(page.locator("#ask")).toContainText("Order for week 4");
  for (let week = 2; week <= 24; week++) {
    await page.keyboard.type("9"); // the old number is selected, so typing replaces it
    await expect(page.locator("#go")).toHaveText("Order 9");
    await page.keyboard.press("Enter");
    if (week < 24) await expect(page.locator("#ask")).toContainText(`Order for week ${week + 3}`);
  }
  await expect(page.locator("#go")).toHaveText("Lift the fog");
  expect(await focused(page)).toBe("go");
  await rest(page);
  await page.keyboard.press("Enter");
  await expect(page.locator("#head")).toContainText("People wanted");
  expect(await focused(page)).toBe("head");

  const answer = page.locator("#answer");
  const costs = page.locator("#bars b").first();
  const atOne = [await answer.textContent(), await costs.textContent()];
  await tabTo("");
  while (!(await page.evaluate(() => document.activeElement?.matches("[name=price]")))) {
    await page.keyboard.press(tab);
  }
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: "€0.40" })).toBeChecked();
  expect([await answer.textContent(), await costs.textContent()]).not.toEqual(atOne);
});

test("a finger that clicks on after the last order doesn't lift the fog", async ({ open, page }) => {
  await page.clock.install();
  await open();
  await page.locator("#units").fill("8");
  await page.locator("#rush").click();
  const [go, fog] = [page.locator("#go"), page.locator("#main:not(.done)")];
  await expect(go).toHaveText("Lift the fog");
  // Now only the test moves the time.
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
  await page.locator("#afresh").click();
  await expect(go).toHaveText("Order 12");
  for (let week = 1; week <= 24; week++) {
    await go.click();
    await expect(go).toHaveText(week < 24 ? "Order 12" : "Lift the fog");
    if (week < 24) await expect(page.locator("#ask")).toContainText(`Order for week ${week + 3}`);
  }
  for (let i = 0; i < 6; i++) {
    await page.clock.runFor(160);
    await go.click();
    await expect(said(page)).toContainText("Weeks 25 and 26 ran by themselves");
    await expect(fog).toBeVisible();
  }
  await page.clock.runFor(490);
  await go.click();
  await page.clock.runFor(490);
  await go.press("Enter");
  await expect(fog).toBeVisible();
  await page.clock.runFor(510);
  await go.click();
  await expect(page.locator("#head")).toContainText("People wanted");
});

test("a click right after a number was typed counts", async ({ open }) => {
  const page = await open();
  await page.locator("#units").fill("15");
  const go = page.locator("#go");
  await expect(go).toHaveText("Order 15");
  const words = await go.evaluateHandle((button) => button.firstChild);
  await go.hover();
  await page.mouse.down();
  // Now the field has lost the focus. Safari forgets the click if the words under it were put in anew.
  expect(await go.evaluate((button, before) => button.firstChild === before, words)).toBe(true);
  await page.mouse.up();
  await expect(page.locator("#ask")).toContainText("Order for week 4");
});

test("the buttons order one more, one less, until the shelf is empty, and to the end", async ({
  open,
}) => {
  const page = await open();
  await page.locator("#more").click();
  await expect(page.locator("#go")).toHaveText("Order 13");
  for (let i = 0; i < 15; i++) await page.locator("#less").click();
  await expect(page.locator("#go")).toHaveText("Order 0");
  await page.locator("#units").fill("6");

  const weeks = byHand(shop, demand, ROW, Array<number>(24).fill(6));
  const first = weeks.findIndex(({ left }) => left === 0) + 1;
  await page.locator("#again").click();
  await expect(said(page)).toHaveText(
    `Weeks 1 to ${first} went by. Week ${first}: ${weeks[first - 1]!.sold} sold, then the shelf was empty. ` +
      `At least ${weeks[first - 1]!.sold} wanted.`,
  );
  await page.locator("#again").click(); // the next week ends empty as well, or the shelf fills up
  const next = weeks.findIndex(({ left }, week) => week >= first && left === 0) + 1;
  await expect(page.locator("#ask")).toContainText(`Order for week ${next + 3}`);

  await page.locator("#rush").click();
  await expect(page.locator("#go")).toHaveText("Lift the fog");
  await expect(said(page)).toContainText("Weeks 25 and 26 ran by themselves, too late for an order.");
  await liftFog(page);
  const sold = weeks.reduce((all, week) => all + week.sold, 0);
  await expect(page.locator("#head")).toContainText(`You sold ${sold}.`);
});

test("what the desk says is what the shop knows, week by week", async ({ open }) => {
  const page = await open();
  await expect(said(page)).toHaveText(
    "In the 13 weeks before you, it sold about 12 a week, never more than 20.",
  );
  const orders = WAYS["by chance"]!(shop, ROW);
  const weeks = byHand(shop, demand, ROW, orders);
  let stock = 0;
  const [leftOver, missed] = [page.locator("#money dd").first(), page.locator("#money dd").last()];
  await expect(missed).toHaveText("€0.00");
  for (const [t, units] of orders.slice(0, 12).entries()) {
    const facts = (await page.locator("#facts dd").allTextContents()).map(Number);
    const before = t ? weeks[t - 1]!.left : shop.opening.shelf[ROW]!;
    expect(facts).toEqual([before, weeks[t]!.arrived, weeks[t + 1]!.arrived]);
    await order(page, units);
    const { sold, left, start } = weeks[t]!;
    stock += left;
    await expect(said(page)).toHaveText(
      start === 0
        ? `Week ${t + 1}: nothing to sell, so nobody knows what was wanted.`
        : left === 0
          ? `Week ${t + 1}: ${sold} sold, then the shelf was empty. At least ${sold} wanted.`
          : `Week ${t + 1}: ${sold} sold, ${left} left over.`,
    );
    await expect(leftOver).toHaveText(`€${(0.2 * stock).toFixed(2)}`);
    // As long as something was left each week, the shop does know that it missed nobody.
    const sure = weeks.slice(0, t + 1).every((week) => week.left > 0);
    await expect(missed).toHaveText(sure ? "€0.00" : "nobody knows");
  }
});

test("the table says what the picture says, before and after the fog", async ({ open }) => {
  const page = await open("?product=61-39");
  const row = shop.rows.indexOf("61-39");
  const orders = WAYS["by chance"]!(shop, row);
  const weeks = byHand(shop, demand, row, orders);
  await page.locator("#table summary").click();
  const cells = () =>
    page
      .locator("#rows tr")
      .evaluateAll((rows) =>
        rows.map((one) => [...one.children].map((cell) => (cell as HTMLElement).innerText.trim())),
      );
  const past = shop.history.sold[row]!.slice(-6);

  await playAll(page, orders.slice(0, 9));
  const known = await cells();
  expect(known).toHaveLength(6 + 9 + 2);
  past.forEach((sold, i) => expect(known[i]).toEqual([expect.stringContaining("before you"), "–", "–", String(sold), "–", "–", "–"]));
  weeks.slice(0, 9).forEach(({ arrived, start, sold, left }, t) => {
    const wanted = start === 0 ? "not known" : left === 0 ? `at least ${sold}` : String(sold);
    const right = [arrived, start, sold, left, wanted, orders[t]].map(String);
    expect(known[6 + t]!.slice(1)).toEqual(right);
  });
  expect(known[15]).toEqual(["10 19 Dec", String(weeks[9]!.arrived), String(weeks[9]!.start), "–", "–", "–", "–"]);
  expect(known[16]).toEqual(["11 26 Dec", String(weeks[10]!.arrived), "–", "–", "–", "–", "–"]);

  await playAll(page, orders.slice(9));
  await liftFog(page);
  const all = await cells();
  expect(all).toHaveLength(6 + 26);
  weeks.forEach(({ arrived, start, wanted, sold, left, missed }, t) => {
    const right = [arrived, start, sold, left, wanted, missed, orders[t] ?? "–"].map(String);
    expect(all[6 + t]!.slice(1)).toEqual(right);
  });
});

test.describe("on a phone", () => {
  test.use({ viewport: PHONE, hasTouch: true, isMobile: true });

  test("a sold-out week shows a plus, a key explains it, and a tap says it in full", async ({
    open,
  }) => {
    const page = await open();
    const orders = Array<number>(24).fill(4);
    const weeks = byHand(shop, demand, ROW, orders);
    await playAll(page, orders.slice(0, 9));
    const empty = weeks.slice(0, 9).flatMap(({ left }, t) => (left === 0 ? [t] : []));
    expect(empty.length).toBeGreaterThan(2);
    const marks = page.locator("#marks span");
    await expect(marks).toHaveText(empty.map((t) => `${weeks[t]!.sold}+`));
    const latest = weeks[empty.at(-1)!]!.sold;
    await expect(page.locator("#key")).toHaveText(`${latest}+ means at least ${latest} wanted`);

    await marks.first().scrollIntoViewIfNeeded();
    const box = (await marks.first().boundingBox())!;
    await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
    const t = empty[0]!;
    await expect(said(page)).toHaveText(
      `Week ${t + 1}: ${weeks[t]!.sold} sold, then the shelf was empty. At least ${weeks[t]!.sold} wanted.`,
    );
  });
});

test("after the end a week tells what people wanted, and the shelf can be run again", async ({
  open,
}) => {
  const page = await open();
  const orders = Array<number>(24).fill(8);
  const weeks = byHand(shop, demand, ROW, orders);
  await page.locator("#units").fill("8");
  await page.locator("#rush").click();
  await expect(page.locator("#go")).toHaveText("Lift the fog");
  await liftFog(page);
  const t = weeks.findIndex(({ missed }) => missed > 0);
  const { wanted, sold, missed } = weeks[t]!;
  await page.locator(".rail span", { hasText: RegExp(`^${t + 1}$`) }).hover();
  await expect(said(page)).toHaveText(
    `Week ${t + 1}: people wanted ${wanted}. ${sold} sold, ${missed} missed.`,
  );

  await page.locator("#replay").click();
  await expect(page.locator("#head")).toHaveText(
    "An empty shelf can’t tell you how many people wanted more.",
  );
  await expect(page.locator("#go")).toHaveText("Order 12");
  await expect(page.locator("#main")).not.toHaveClass(/done/);
  await expect(page.locator("#rows tr")).toHaveCount(6 + 2);
});

test("a page that was thrown away comes back to its week", async ({ open }) => {
  const page = await open();
  await playAll(page, [3, 14, 7]);
  const before = await page.locator("#facts").textContent();
  await page.reload();
  await expect(said(page)).toContainText("Your shelf is as you left it. Week 3:");
  expect(await page.locator("#facts").textContent()).toBe(before);
  await expect(page.locator("#go")).toHaveText("Order 7");

  await page.locator("#afresh").click();
  await expect(page.locator("#ask")).toContainText("Order for week 3");
  await page.reload();
  await expect(said(page)).toContainText("In the 13 weeks before you");
  // Another product is another game.
  await playAll(page, [3]);
  await page.goto(`${page.url()}?product=61-39`);
  await expect(said(page)).toContainText("In the 13 weeks before you, it sold about 3 a week");
});
