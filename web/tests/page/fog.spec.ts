/** The page can't know: the same record looks the same to the pixel, whatever people really wanted. */
import type { Page } from "@playwright/test";

import { bundledShop } from "../data";
import { byHand } from "../ways";
import {
  bundledDemand,
  DESK,
  ended,
  expect,
  liftFog,
  openStill,
  order,
  packs,
  PHONE,
  pixels,
  serve,
  serveWith,
  test,
  watch,
  whole,
  type Site,
  type Whole,
} from "./site";

const shop = bundledShop();
const demand = bundledDemand();
const ROW = shop.rows.indexOf("4-124");
const ORDERS = [12, 0, 25, 6, 9, 14, 30, 0, 8, 12, 12, 3, 18, 20, 5, 5, 16, 11, 0, 13, 22, 9, 12, 10];

/** Keeps every message that a worker sends, and how many milliseconds each answer took. */
function listen(): void {
  const [heard, waits]: [string[], number[]] = [[], []];
  const Real = window.Worker;
  window.Worker = class extends Real {
    asked = 0;
    constructor(address: string | URL, options?: WorkerOptions) {
      super(address, options);
      this.addEventListener("message", ({ data }) => {
        waits.push(performance.now() - this.asked);
        heard.push(JSON.stringify(data));
      });
    }
    override postMessage(message: unknown): void {
      this.asked = performance.now();
      super.postMessage(message);
    }
  };
  Object.assign(window, { heard, waits });
}
const heard = (page: Page) =>
  page.evaluate(() => (window as unknown as { heard: string[] }).heard);
const waits = (page: Page) =>
  page.evaluate(() => (window as unknown as { waits: number[] }).waits);
const middle = (list: number[]) => list.toSorted((a, b) => a - b)[Math.floor(list.length / 2)]!;

/** On a phone the page scrolls gently after an order. Waits until it stands still, and says where. */
async function standing(page: Page): Promise<number> {
  const at = () => page.evaluate(() => scrollY);
  for (let last = -1; ; await page.waitForTimeout(100)) {
    const now = await at();
    if (now === last) return now;
    last = now;
  }
}

/** The page twice. In the second one, 40 more people stand before each shelf that these orders leave empty. */
async function twoWorlds(orders: number[]) {
  const more = structuredClone(demand.wanted);
  const empty = byHand(shop, demand, ROW, orders).flatMap(({ left }, week) => (left ? [] : [week]));
  for (const week of empty) more[ROW]![week]! += 40;
  expect(empty.length).toBeGreaterThan(5);
  return { empty, sites: [await serve(), await serveWith(more)] as const };
}

for (const [name, viewport] of Object.entries({ "wide page": DESK, phone: PHONE })) {
  test(`on a ${name}, 40 more people behind each empty shelf change nothing until the end, whatever moves`, async ({
    browser,
  }) => {
    test.setTimeout(120_000);
    const [single, many] = [17, 6];
    const orders = [...ORDERS.slice(0, single), ...Array<number>(24 - single).fill(many)];
    const { empty, sites } = await twoWorlds(orders);
    const visit = async (site: Site) => {
      const page = await (await browser.newContext({ viewport })).newPage();
      await page.addInitScript(listen);
      await openStill(page, site.url, /^Order 12$/);
      return page;
    };
    const [a, b] = [await visit(sites[0]), await visit(sites[1])];
    const both = async (act: (page: Page) => Promise<unknown>) => {
      await act(a);
      await act(b);
    };
    const same = async (when: string) => {
      expect(await heard(b), `messages ${when}`).toEqual(await heard(a));
      const code = (page: Page) => page.evaluate(() => document.documentElement.outerHTML);
      expect(await code(b), `the page's code ${when}`).toBe(await code(a));
      expect(await pixels(b), `the picture ${when}`).toEqual(await pixels(a));
    };

    await same("at the start");
    const calm = await pixels(a);
    await both((page) => page.clock.runFor(3000));
    await same("after three seconds of wind");
    expect(await pixels(a), "the fog has moved").not.toEqual(calm);
    for (const [week, units] of orders.slice(0, single).entries()) {
      await both((page) => order(page, units));
      // Each week is looked at in another moment, most of them while the week passes.
      const moment = 20 + ((week * 97) % 450);
      await both((page) => page.clock.runFor(moment));
      await same(`${moment} ms into week ${week + 1}`);
    }
    await both((page) => page.locator("#units").fill(String(many)));
    await both((page) => page.locator("#rush").click());
    await both((page) => expect(page.locator(".rail .now")).toHaveText(/^(week )?19$/));
    for (const moment of [150, 400, 330]) {
      await both((page) => page.clock.runFor(moment));
      await same(`${moment} ms further in a run`);
    }
    await both((page) => page.clock.runFor(1000));
    await both((page) => expect(page.locator("#go")).toHaveText("Lift the fog"));
    await same("when the half year is over");
    // A phone scrolls gently, in its own time and not in the test's. Each such step counts as a touch, so the
    // fog can't come to rest before the page stands still.
    await both(standing);
    await both((page) => page.clock.fastForward(70_000));
    await both((page) => page.clock.runFor(100));
    await same("a minute later, at rest");
    expect(await standing(b)).toBe(await standing(a));
    const [seenA, seenB] = [await a.screenshot({ fullPage: true }), await b.screenshot({ fullPage: true })];
    expect(seenB.equals(seenA)).toBe(true);

    // Only the shop's own log was ever sent, and it knows no demand.
    for (const message of await heard(a)) {
      const { id, log, ending, ...rest } = JSON.parse(message);
      expect([typeof id, ending, rest]).toEqual(["number", null, {}]);
      expect(Object.keys(log).sort()).toEqual([
        "before",
        "endedEmpty",
        "nothingToSell",
        "ordered",
        "product",
        "shelf",
        "sold",
        "transit",
        "weeks",
      ]);
    }

    await both((page) => page.locator("#go").press("Enter"));
    await both((page) => expect(page.locator("#main")).toHaveClass(/done/));
    await both(ended);
    expect(await pixels(b)).not.toEqual(await pixels(a));
    const wanted = Number((await a.locator("#head").innerText()).match(/\d+/)![0]);
    await expect(b.locator("#head")).toContainText(`People wanted ${wanted + 40 * empty.length}.`);
    for (const site of sites) site.close();
  });
}

test("an answer takes no longer when more was missed", async ({ browser }) => {
  const { empty, sites } = await twoWorlds(ORDERS);
  // A visitor could feel that. The first answer comes before any order. A single one can be late, the
  // middle one of so many can't.
  const middles: number[] = [];
  for (const site of sites) {
    const page = await (await browser.newContext()).newPage();
    await page.addInitScript(listen);
    await page.goto(site.url);
    await expect(page.locator("#go")).toHaveText("Order 12");
    for (const units of ORDERS) await order(page, units);
    const all = await waits(page);
    middles.push(middle(empty.filter((week) => week < 24).map((week) => all[week + 1]!)));
    site.close();
  }
  expect(Math.abs(middles[1]! - middles[0]!), "milliseconds between two answers").toBeLessThan(50);
});

test("fog lies above each shelf that ended empty, and only there and over the weeks to come", async ({
  open,
  page,
}) => {
  await page.setViewportSize(DESK);
  await open();
  await page.evaluate(whole);
  const played = 12;
  for (const units of ORDERS.slice(0, played)) await order(page, units);
  const weeks = byHand(shop, demand, ROW, ORDERS).slice(0, played);
  const most = Math.max(...weeks.map(({ start }) => start), 31);
  const marks = weeks
    .filter(({ left }) => left === 0)
    .map(({ start, sold }) => (start ? `at least${sold}wanted` : "nobody?knows"));
  await expect(page.locator("#marks span")).toHaveText(marks);

  // How light the air is over each week, above its packs and its mark, and below the bank of fog.
  await ended(page);
  const light = await page.evaluate(
    ({ starts, most }) => {
      const room = document.querySelector<HTMLElement>(".room")!;
      const { pen, dots } = (window as unknown as Whole).whole();
      const names = [...document.querySelectorAll<HTMLElement>(".rail span")].slice(1);
      return starts.map((start, week) => {
        const middle = names[week]!.offsetLeft;
        const top = room.offsetTop + 60;
        const packs = ((room.offsetHeight - 52) * (start + 2)) / most;
        const tall = room.offsetTop + room.offsetHeight - packs - 62 - top;
        if (tall < 14) return null;
        const area = [middle - 8, top, 16, tall].map((n) => Math.round(n * dots));
        const { data } = pen.getImageData(...(area as [number, number, number, number]));
        let sum = 0;
        for (let i = 0; i < data.length; i += 4) sum += data[i]!; // red: 23 on the ground, 235 in fog
        return sum / (data.length / 4);
      });
    },
    { starts: weeks.map(({ start }) => start).concat(0, 0), most },
  );
  let [dark, clear] = [0, 0];
  weeks.forEach(({ left }, week) => {
    if (light[week] === null) return;
    if (left === 0) {
      expect(light[week], `week ${week + 1} ended empty`).toBeGreaterThan(150);
      dark++;
    } else {
      expect(light[week], `week ${week + 1} had packs left`).toBeLessThan(40);
      clear++;
    }
  });
  expect(Math.min(dark, clear)).toBeGreaterThan(2);
  for (const coming of light.slice(played)) expect(coming).toBeGreaterThan(150);
});

for (const [name, viewport] of Object.entries({ "wide page": DESK, phone: PHONE })) {
  test(`on a ${name}, what the shop knows of the weeks to come stands over these weeks`, async ({ page, open }) => {
    await page.setViewportSize(viewport);
    await open();
    /** How much of the layer of outlines is over the next three weeks, one by one, and how much is elsewhere. */
    const inked = () =>
      page.evaluate(() => {
        const plan = document.querySelector<HTMLCanvasElement>("#plan")!;
        const at = plan.getBoundingClientRect();
        const { data } = plan.getContext("2d")!.getImageData(0, 0, plan.width, plan.height);
        const names = [...document.querySelectorAll<HTMLElement>(".rail :is(.now, .due)")].filter(
          (name) => name.offsetHeight > 0,
        );
        const [one, two] = [...document.querySelectorAll<HTMLElement>(".rail span:not(.past)")].filter(
          (name) => name.offsetHeight > 0,
        );
        const pitch = two!.offsetLeft - one!.offsetLeft;
        const weeks = names.map((name) => {
          const rail = name.parentElement!.getBoundingClientRect();
          const { height } = name.parentElement!.previousElementSibling!.getBoundingClientRect();
          return { middle: rail.left + name.offsetLeft, base: rail.top, room: rail.top - height, ink: 0 };
        });
        let elsewhere = 0;
        for (let i = 3; i < data.length; i += 4) {
          if (data[i] === 0) continue;
          const [x, y] = [((i - 3) / 4) % plan.width, Math.floor((i - 3) / 4 / plan.width)];
          const [left, top] = [at.left + (x * at.width) / plan.width, at.top + (y * at.height) / plan.height];
          const week = weeks.find(
            ({ middle, base, room }) => Math.abs(left + 0.5 - middle) < pitch / 2 && top < base && top > room,
          );
          if (week) week.ink++;
          else elsewhere++;
        }
        return { weeks: weeks.map(({ ink }) => ink), elsewhere };
      });
    // On a phone the weeks from 14 on stand on the lower board.
    for (let played = 0; played < 23; played++) {
      await ended(page);
      const { weeks, elsewhere } = await inked();
      expect(weeks, `after ${played} weeks`).toHaveLength(3);
      for (const ink of weeks) expect(ink, `after ${played} weeks`).toBeGreaterThan(30);
      expect(elsewhere, `after ${played} weeks`).toBe(0);
      await order(page, 12);
    }
  });
}

test("the layers of packs lie on whole pixels, or they would be blurred", async ({ browser }) => {
  const site = await serve();
  for (const deviceScaleFactor of [1.25, 2, 3]) {
    const page = await (await browser.newContext({ viewport: PHONE, deviceScaleFactor })).newPage();
    await page.goto(site.url);
    await expect(page.locator("#go")).toHaveText("Order 12");
    for (let week = 1; week <= 4; week++) {
      await order(page, 12);
      await ended(page);
      const layers = await page.locator(":is(#view, #plan)").evaluateAll((all) =>
        (all as HTMLCanvasElement[]).map((one) => {
          const { width, height, transform } = getComputedStyle(one);
          const { e, f } = new DOMMatrix(transform);
          const dots = Math.min(devicePixelRatio, 2);
          return { box: [e, f, parseFloat(width), parseFloat(height)], own: [one.width / dots, one.height / dots] };
        }),
      );
      for (const { box, own } of layers) {
        expect(box.map((length) => length % 1), `week ${week} at ${deviceScaleFactor}`).toEqual([0, 0, 0, 0]);
        expect(own).toEqual(box.slice(2));
      }
    }
    await page.context().close();
  }
  site.close();
});

// Slow, middle and fast: such a shelf holds a few packs, or up to a hundred.
for (const [product, much] of [["61-34", 1], ["4-124", 1], ["60-23", 4]] as const) {
  test(`the picture of ${product} holds one pack for each unit: sold, left over, on its way and missed`, async ({
    page,
  }) => {
    await page.setViewportSize(DESK);
    await page.addInitScript(watch);
    const site = await serve();
    await page.goto(`${site.url}?product=${product}`);
    await expect(page.locator("#go")).toHaveText(/^Order \d+$/);
    const some = (parts: Record<string, number>) =>
      Object.fromEntries(Object.entries(parts).filter(([, n]) => n > 0));
    const [SOLD, LEFT] = ["#f6faf4", "#a3c7b1"];
    const [HERE, SOON, WISH] = ["#2a5a42", "#2a5a42 dashed", "#0c2419 dashed"];

    const orders = ORDERS.map((units) => units * much);
    const weeks = byHand(shop, demand, shop.rows.indexOf(product), orders);
    for (const units of orders.slice(0, 9)) await order(page, units);
    await page.locator("#units").fill("7");
    expect(await packs(page, 12)).toEqual([
      ...weeks.slice(0, 9).map(({ sold, left }) => some({ [SOLD]: sold, [LEFT]: left })),
      some({ [HERE]: weeks[9]!.start }),
      some({ [SOON]: weeks[10]!.arrived }),
      { [WISH]: 7 },
    ]);

    for (const units of orders.slice(9)) await order(page, units);
    await liftFog(page);
    expect(await packs(page, 26)).toEqual(
      weeks.map(({ sold, left, missed }) => some({ [SOLD]: sold, [LEFT]: left, stripes: missed })),
    );
    site.close();
  });
}

test("packs that nobody could see one by one are drawn as one column", async ({ page }) => {
  await page.setViewportSize(DESK);
  await page.addInitScript(watch);
  const site = await serve();
  await page.goto(`${site.url}?product=60-23`);
  await expect(page.locator("#go")).toHaveText(/^Order \d+$/);
  await page.locator("#units").fill("999");
  await page.locator("#rush").click();
  await ended(page);
  await expect(page.locator("#go")).toHaveText("Lift the fog");
  const [first, ...later] = (await packs(page, 26)).reverse();
  expect(first).toEqual({ "#f6faf4": 1, "#a3c7b1": 1 });
  for (const week of later) expect(Object.values(week).every((columns) => columns === 1)).toBe(true);
  await liftFog(page);
  for (const week of await packs(page, 26)) {
    expect(Object.values(week).every((columns) => columns === 1)).toBe(true);
  }
  site.close();
});
