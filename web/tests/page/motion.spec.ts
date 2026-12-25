/** What moves, and when nothing may. In most of these tests only the test moves the time on. */
import type { Page } from "@playwright/test";

import { bundledShop } from "../data";
import { byHand } from "../ways";
import {
  bundledDemand,
  DESK,
  ended,
  expect,
  fogs,
  openStill,
  order,
  packs,
  PHONE,
  pixels,
  seen,
  serve,
  strokes,
  test as base,
  watch,
} from "./site";

const shop = bundledShop();
const demand = bundledDemand();
const ROW = shop.rows.indexOf("4-124");

/** The start page on a wide screen, whose time stands still. */
const test = base.extend<{ still: Page }>({
  still: async ({ page }, use) => {
    await page.setViewportSize(DESK);
    await page.addInitScript(watch);
    const site = await serve();
    await openStill(page, site.url, /^Order 12$/);
    await use(page);
    site.close();
  },
});
const [go, said, ask, now] = ["#go", "#said", "#ask", ".rail .now"].map(
  (id) => (page: Page) => page.locator(id),
) as [Locate, Locate, Locate, Locate];
type Locate = (page: Page) => ReturnType<Page["locator"]>;
/** Whether anything is drawn while so much time goes by. */
async function draws(page: Page, ms: number): Promise<boolean> {
  const before = await strokes(page);
  await page.clock.runFor(ms);
  return (await strokes(page)) > before;
}

// ---- the fog by itself ----

test("the fog drifts, and nothing else does", async ({ still }) => {
  const { mist, ...rest } = await pixels(still);
  await still.clock.runFor(4000);
  const { mist: later, ...then } = await pixels(still);
  expect(later).not.toBe(mist);
  expect(then).toEqual(rest);
});

test("what stands still is no larger than it must be", async ({ still }) => {
  // Without a graphics card, a browser copies the whole of every layer for each picture of the fog.
  const { scene, view, plan, ground } = await still.evaluate(() => {
    const { clientWidth, clientHeight } = document.querySelector("#scene")!;
    const size = (id: string) => {
      const { width, height } = document.querySelector<HTMLCanvasElement>(`#${id}`)!;
      return width * height;
    };
    return { scene: clientWidth * clientHeight, view: size("view"), plan: size("plan"), ground: size("ground") };
  });
  expect(view).toBeLessThan(0.5 * scene);
  expect(plan + ground).toBeLessThan(0.1 * scene);
});

test("it comes to rest a minute after the last touch, and the next touch wakes it", async ({ still }) => {
  await still.clock.fastForward(55_000);
  expect(await draws(still, 200)).toBe(true);
  await still.clock.fastForward(5_000);
  await still.clock.runFor(4_000); // the wind doesn't stop at once
  expect(await draws(still, 5_000)).toBe(false);
  await still.mouse.move(700, 300);
  expect(await draws(still, 200)).toBe(true);
});

test("nothing is drawn while the tab is hidden", async ({ still }) => {
  const hide = (hidden: boolean) =>
    still.evaluate((hidden) => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
      document.dispatchEvent(new Event("visibilitychange"));
    }, hidden);
  expect(await draws(still, 500)).toBe(true);
  await hide(true);
  expect(await draws(still, 3000)).toBe(false);
  const before = await strokes(still);
  await still.evaluate(() => document.getElementById("more")!.click());
  expect(await strokes(still)).toBe(before);
  // What has changed meanwhile is drawn once there is somebody to see it.
  await hide(false);
  expect((await packs(still, 3))[2]).toEqual({ "#0c2419 dashed": 13 });
  expect(await draws(still, 500)).toBe(true);
});

test("nothing is drawn while the shelf is out of sight", async ({ still }) => {
  expect(await draws(still, 500)).toBe(true);
  await still.locator("footer").scrollIntoViewIfNeeded();
  await seen(still);
  expect(await draws(still, 3000)).toBe(false);
  await still.locator("#head").scrollIntoViewIfNeeded();
  await seen(still);
  expect(await draws(still, 500)).toBe(true);
});

test("nothing moves when less movement is asked for", async ({ page }) => {
  await page.setViewportSize(DESK);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.addInitScript(watch);
  const site = await serve();
  await openStill(page, site.url);
  expect(await draws(page, 5000)).toBe(false);
  // Each change is there at once and as a whole, although the time stands still.
  const weeks = byHand(shop, demand, ROW, Array<number>(24).fill(6));
  await order(page, 6);
  expect((await packs(page, 1))[0]).toEqual({ "#f6faf4": weeks[0]!.sold, "#a3c7b1": weeks[0]!.left });
  expect(await draws(page, 1000)).toBe(false);
  await page.locator("#rush").click();
  await expect(go(page)).toHaveText("Lift the fog");
  expect(await draws(page, 600)).toBe(false);
  await go(page).click();
  await expect(page.locator("#main")).toHaveClass(/done/);
  await expect(page.locator(".old")).toHaveCount(0);
  expect((await packs(page, 26)).map(({ stripes = 0 }) => stripes)).toEqual(
    weeks.map(({ missed }) => missed),
  );
  await expect(page.locator("#title")).toHaveCSS("opacity", "1");
  expect(await draws(page, 5000)).toBe(false);
  await page.getByRole("radio", { name: "€0.20" }).check();
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
  site.close();
});

// ---- a week passes ----

test("a week passes in 0.4 seconds, and leaves the picture that a still page has", async ({ still, browser }) => {
  // The first week that ends with an empty shelf, when so much is ordered each week.
  const units = 4;
  const weeks = byHand(shop, demand, ROW, Array<number>(24).fill(units));
  const last = weeks.findIndex(({ left }) => left === 0);
  expect(weeks[last]!.sold).toBeGreaterThan(8);
  for (let week = 0; week < last; week++) await order(still, units);
  await ended(still);
  const start = await pixels(still);
  await order(still, units);
  await expect(said(still)).toContainText(`Week ${last + 1}:`); // the words don't wait
  /** The sold packs of the week that passes, and how much of its mark is to be seen. */
  const sold: number[] = [];
  const marked: number[] = [];
  for (const ms of [40, 80, 80, 80, 80]) {
    await still.clock.runFor(ms);
    sold.push((await packs(still, last + 1))[last]!["#f6faf4"] ?? 0);
    marked.push(Number(await still.locator("#marks span").last().evaluate((one) => getComputedStyle(one).opacity)));
  }
  expect(sold[0]).toBe(0);
  expect(sold).toEqual([...sold].sort((a, b) => a - b));
  expect(new Set(sold).size, "one after another").toBeGreaterThan(3);
  expect(sold.at(-1)).toBe(weeks[last]!.sold);
  expect(marked[0]).toBe(0);
  await still.clock.runFor(60);
  const after = await pixels(still);
  expect(after).not.toEqual(start);
  await still.clock.runFor(1000);
  const later = await pixels(still);
  const known = ({ ground, view, plan }: typeof later) => ({ ground, view, plan });
  expect(known(later), "it is over").toEqual(known(after));

  const page = await (await browser.newContext({ viewport: DESK, reducedMotion: "reduce" })).newPage();
  await page.goto(still.url());
  await expect(go(page)).toHaveText("Order 12");
  await page.evaluate(() => document.fonts.ready);
  for (let week = 0; week <= last; week++) await order(page, units);
  expect(known(later)).toEqual(known(await pixels(page)));
  const marks = (one: Page) => one.locator("#marks").innerHTML();
  expect(await marks(still)).toBe(await marks(page));
});

test("a click ends the movement before it, and none is lost or counts twice", async ({ still }) => {
  // The time stands still or moves too little, so each click meets the movement of the one before.
  for (let week = 1; week <= 6; week++) {
    await go(still).click();
    await expect(ask(still)).toContainText(`Order for week ${week + 3}`);
    if (week % 2) await still.clock.runFor(130);
  }
  // Faster than the shop answers, and with another amount in between.
  await still.evaluate(() => {
    const press = (id: string) => document.getElementById(id)!.click();
    for (const id of ["go", "go", "more", "go", "go", "less", "go"]) press(id);
  });
  await expect(ask(still)).toContainText("Order for week 14");
  const orders = [...Array<number>(8).fill(12), 13, 13, 12];
  const weeks = byHand(shop, demand, ROW, [...orders, ...Array<number>(13).fill(0)]);
  await ended(still);
  const facts = await still.locator("#facts dd").allTextContents();
  expect(facts.map(Number)).toEqual([weeks[10]!.left, weeks[11]!.arrived, weeks[12]!.arrived]);
  await expect(now(still)).toHaveText("week 12");
  const drawn = await packs(still, 11);
  expect(drawn.map((week) => week["#f6faf4"] ?? 0)).toEqual(weeks.slice(0, 11).map(({ sold }) => sold));
});

test("a click gets one picture, however much it changes", async ({ still }) => {
  await still.locator("#rush").click();
  await expect(now(still)).toHaveText("week 2"); // the shop has answered, and the first week begins to pass
  await still.clock.runFor(600);
  const before = await fogs(still);
  await still.evaluate(() => document.getElementById("less")!.click());
  await expect(go(still)).toHaveText("Lift the fog");
  expect((await fogs(still)) - before).toBe(1);
});

test("a tap on a week ends the movement and says that week's numbers", async ({ still }) => {
  const weeks = byHand(shop, demand, ROW, Array<number>(24).fill(12));
  for (let week = 0; week < 3; week++) await order(still, 12);
  await still.clock.runFor(100);
  const box = (await still.locator(".rail span", { hasText: /^2$/ }).boundingBox())!;
  await still.mouse.click(box.x + box.width / 2, box.y - 30);
  await expect(said(still)).toHaveText(`Week 2: ${weeks[1]!.sold} sold, ${weeks[1]!.left} left over.`);
  await expect(now(still)).toHaveText("week 4");
  expect((await packs(still, 3))[2]).toEqual({ "#f6faf4": weeks[2]!.sold, "#a3c7b1": weeks[2]!.left });
});

test("a run passes eight weeks a second and stops at the first empty shelf", async ({ still }) => {
  const weeks = byHand(shop, demand, ROW, Array<number>(24).fill(12));
  const first = weeks.findIndex(({ left }) => left === 0) + 1;
  expect(first).toBeGreaterThan(5);
  await still.locator("#again").click();
  await expect(now(still)).toHaveText("week 2"); // the first week passes
  await still.clock.runFor(20); // a picture comes up to 16 ms after its time
  for (let week = 2; week <= first; week++) {
    await still.clock.runFor(125);
    await expect(now(still)).toHaveText(`week ${week + 1}`);
  }
  await expect(said(still)).not.toContainText("went by");
  await still.clock.runFor(125);
  await expect(said(still)).toContainText(`Weeks 1 to ${first} went by. Week ${first}:`);
  await still.clock.runFor(2000);
  await expect(now(still)).toHaveText(`week ${first + 1}`);

  // Another click doesn't have to wait for a run either.
  await still.locator("#rush").click();
  await expect(now(still)).toHaveText(`week ${first + 2}`);
  await still.locator("#game").click({ position: { x: 5, y: 300 } });
  await expect(go(still)).toHaveText("Lift the fog");
});

// ---- the fog lifts ----

/** Plays to the end and presses the button. The fog hasn't begun to lift yet. */
async function lift(page: Page, units: number) {
  await page.locator("#units").fill(String(units));
  await page.locator("#rush").click();
  await expect(now(page)).toHaveText("week 2");
  await ended(page);
  await expect(go(page)).toHaveText("Lift the fog");
  await page.clock.runFor(600);
  await go(page).press("Enter");
  await expect(page.locator("#main")).toHaveClass(/done/);
  return byHand(shop, demand, ROW, Array<number>(24).fill(units));
}
const opacity = (page: Page, id: string) =>
  page.locator(id).evaluate((one) => Number(getComputedStyle(one).opacity));
const striped = async (page: Page) => (await packs(page, 26)).map(({ stripes = 0 }) => stripes);

test("the fog lifts from left to right in 3.6 seconds, and what was missed comes out of it", async ({ still }) => {
  const weeks = await lift(still, 7);
  const missed = weeks.map((week) => week.missed);
  // Whoever hears the page has the whole end at once. Whoever sees it sees no words yet.
  await expect(still.getByRole("heading", { level: 1 })).toHaveText(/^People wanted\s\d+\. You\ssold\s\d+\.$/);
  await expect(still.getByRole("heading", { name: "Run another shelf" })).toHaveCount(1);
  expect(await still.evaluate(() => document.activeElement?.id)).toBe("head");
  expect(await opacity(still, "#title")).toBe(0);
  expect(await opacity(still, ".judged")).toBe(0);

  const third = 1200;
  let shown = await striped(still);
  expect(shown).toEqual(missed.map(() => 0));
  for (const part of [1, 2]) {
    await still.clock.runFor(third);
    const next = await striped(still);
    // Where the front has passed all is there, and where it hasn't been nothing is.
    const edge = next.findLastIndex((units) => units > 0);
    expect(edge, `the last week with something missed at ${part} thirds`).toBeLessThan(26 - 6 / part);
    next.slice(0, Math.max(edge - 7, 0)).forEach((units, week) => expect(units).toBe(missed[week]));
    next.forEach((units, week) => expect(units).toBeGreaterThanOrEqual(shown[week]!));
    shown = next;
    expect(await opacity(still, "#title"), "the title waits for the fog to go").toBe(0);
  }
  expect(shown, "at two thirds some of it is there").not.toEqual(missed.map(() => 0));
  await still.clock.runFor(third + 50);
  expect(await striped(still)).toEqual(missed);
  await expect(still.locator(".old")).toHaveCount(0);
  for (const id of ["#title", ".judged", "#table"]) expect(await opacity(still, id)).toBe(1);
  expect(await draws(still, 5000), "it lifts once").toBe(false);
});

for (const [name, hurry] of Object.entries({
  "a key": (page: Page) => page.keyboard.press("q"),
  "a click on the shelf": (page: Page) => page.locator("#scene").click({ position: { x: 700, y: 400 } }),
  "a click beside it": (page: Page) => page.locator("#know").click(),
})) {
  test(`${name} ends the lifting at once`, async ({ still }) => {
    const weeks = await lift(still, 7);
    await still.clock.runFor(700);
    await hurry(still);
    await expect(still.locator(".old")).toHaveCount(0);
    expect(await striped(still)).toEqual(weeks.map(({ missed }) => missed));
    expect(await opacity(still, "#title")).toBe(1);
    expect(await draws(still, 4000)).toBe(false);
  });
}

test("after a reload the end stands there, without the movement", async ({ still }) => {
  const weeks = await lift(still, 7);
  await ended(still);
  const end = await pixels(still);
  const words = await still.locator("#title").innerText();
  await still.reload();
  await expect(still.locator("#main")).toHaveClass(/done/);
  await still.evaluate(() => document.fonts.ready);
  await seen(still);
  await expect(still.locator(".old")).toHaveCount(0);
  expect(await striped(still)).toEqual(weeks.map(({ missed }) => missed));
  expect(await still.locator("#title").innerText()).toBe(words);
  expect(await pixels(still)).toEqual(end);
  expect(await draws(still, 4000)).toBe(false);
});

// ---- the page answers while it moves ----

for (const [name, viewport] of Object.entries({ "wide page": DESK, phone: PHONE })) {
  test(`a click during any movement shows its effect within a tenth of a second on a ${name}`, async ({
    browser,
    browserName,
  }) => {
    test.skip(browserName === "webkit", "only Chromium can be made slow");
    const page = await (await browser.newContext({ viewport, deviceScaleFactor: 2 })).newPage();
    const site = await serve();
    await page.goto(site.url);
    await expect(go(page)).toHaveText("Order 12");
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
    /** Milliseconds from a click until the page says what `right` waits for, and that is on the screen. */
    const wait = (id: string, where: string, right: string) =>
      page.evaluate(
        async ([id, where, right]) => {
          const start = performance.now();
          document.getElementById(id!)!.click();
          const said = () => document.querySelector(where!)!.textContent!.includes(right!);
          while (!said()) await new Promise((done) => setTimeout(done));
          await new Promise((done) => requestAnimationFrame(() => setTimeout(done)));
          return Math.round(performance.now() - start);
        },
        [id, where, right],
      );
    const waits: Record<string, number> = {};
    await page.waitForTimeout(500);
    waits["while the fog drifts"] = await wait("more", "#go", "Order 13");
    await wait("go", "#ask", "week 4");
    await page.waitForTimeout(100);
    waits["while a week passes"] = await wait("go", "#ask", "week 5");
    await page.waitForTimeout(500);
    await page.evaluate(() => document.getElementById("rush")!.click());
    await page.waitForTimeout(600);
    waits["while many weeks pass"] = await wait("less", "#go", "Lift the fog");
    await page.waitForTimeout(700);
    await page.evaluate(() => document.getElementById("go")!.click());
    await page.waitForTimeout(1200);
    waits["while the fog lifts"] = await page.evaluate(async () => {
      const start = performance.now();
      document.getElementById("scene")!.click();
      while (document.querySelector(".old")) await new Promise((done) => setTimeout(done));
      await new Promise((done) => requestAnimationFrame(() => setTimeout(done)));
      return Math.round(performance.now() - start);
    });
    console.log(`milliseconds from a click to its effect on a ${name}:`, JSON.stringify(waits));
    for (const [when, ms] of Object.entries(waits)) expect(ms, when).toBeLessThanOrEqual(100);
    site.close();
  });
}
