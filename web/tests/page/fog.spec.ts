/** The page can't know: the same record looks the same to the pixel, whatever people really wanted. */
import type { Page } from "@playwright/test";

import { bundledShop } from "../data";
import { byHand } from "../ways";
import {
  bundledDemand,
  DESK,
  expect,
  liftFog,
  order,
  PHONE,
  pixels,
  serve,
  serveWith,
  test,
  type Site,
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
const standing = (page: Page) =>
  page.evaluate(async () => {
    for (let last = -1; scrollY !== last; await new Promise((done) => setTimeout(done, 100))) last = scrollY;
    return scrollY;
  });

for (const [name, viewport] of Object.entries({ "wide page": DESK, phone: PHONE })) {
  test(`on a ${name}, 40 more people behind each empty shelf change nothing until the end`, async ({
    browser,
  }) => {
    const more = structuredClone(demand.wanted);
    const empty = byHand(shop, demand, ROW, ORDERS).flatMap(({ left }, week) => (left ? [] : [week]));
    for (const week of empty) more[ROW]![week]! += 40;
    expect(empty.length).toBeGreaterThan(5);

    const visit = async (site: Site) => {
      const page = await (await browser.newContext({ viewport })).newPage();
      await page.addInitScript(listen);
      await page.goto(site.url);
      await expect(page.locator("#go")).toHaveText("Order 12");
      await page.evaluate(() => document.fonts.ready);
      return page;
    };
    const sites = [await serve(), await serveWith(more)] as const;
    const [a, b] = [await visit(sites[0]), await visit(sites[1])];
    const same = async (week: number) => {
      expect(await heard(b), `messages by week ${week}`).toEqual(await heard(a));
      const code = (page: Page) => page.evaluate(() => document.documentElement.outerHTML);
      expect(await code(b), `the page's code in week ${week}`).toBe(await code(a));
      expect(await pixels(b), `the picture in week ${week}`).toBe(await pixels(a));
    };
    await same(0);
    for (const [week, units] of ORDERS.entries()) {
      await order(a, units);
      await order(b, units);
      await same(week + 1);
    }
    expect(await standing(b)).toBe(await standing(a));
    const [seenA, seenB] = [await a.screenshot({ fullPage: true }), await b.screenshot({ fullPage: true })];
    expect(seenB.equals(seenA)).toBe(true);
    // Nor does an answer take longer when more was missed: a visitor could feel that. The first answer
    // comes before any order. A single one can be late, the middle one of so many can't.
    const [soon, late] = [await waits(a), await waits(b)].map((all) =>
      middle(empty.filter((week) => week < 24).map((week) => all[week + 1]!)),
    );
    console.log(`times: ${name} ${soon!.toFixed(1)} ${late!.toFixed(1)}`);
    expect(Math.abs(late! - soon!), "milliseconds between two answers").toBeLessThan(50);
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

    await liftFog(a);
    await liftFog(b);
    expect(await pixels(b)).not.toBe(await pixels(a));
    const wanted = Number((await a.locator("#head").innerText()).match(/\d+/)![0]);
    await expect(b.locator("#head")).toContainText(`People wanted ${wanted + 40 * empty.length}.`);
    for (const site of sites) site.close();
  });
}

test("fog lies above each shelf that ended empty, and only there and over the weeks to come", async ({
  open,
}) => {
  const page = await open();
  const played = 12;
  for (const units of ORDERS.slice(0, played)) await order(page, units);
  const weeks = byHand(shop, demand, ROW, ORDERS).slice(0, played);
  const most = Math.max(...weeks.map(({ start }) => start), 31);
  const marks = weeks
    .filter(({ left }) => left === 0)
    .map(({ start, sold }) => (start ? `at least${sold}wanted` : "nobody?knows"));
  await expect(page.locator("#marks span")).toHaveText(marks);

  // How light the air is over each week, above its packs and its mark, and below the bank of fog.
  const light = await page.evaluate(
    ({ starts, most }) => {
      const view = document.querySelector<HTMLCanvasElement>("#view")!;
      const room = document.querySelector<HTMLElement>(".room")!;
      const dots = view.width / view.clientWidth;
      const pen = view.getContext("2d")!;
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

/** Notes the paint of every pack that is drawn, and counts the pictures. */
function watch(): void {
  const seen = { packs: [] as { x: number; paint: string }[], pictures: 0 };
  let open: number[] = [];
  const pen = CanvasRenderingContext2D.prototype;
  const { beginPath, fill, roundRect, stroke, fillRect } = pen;
  pen.beginPath = function () {
    open = [];
    beginPath.call(this);
  };
  pen.roundRect = function (x, y, w, h, r) {
    open.push(x + w / 2);
    roundRect.call(this, x, y, w, h, r);
  };
  pen.fill = function () {
    const paint = typeof this.fillStyle === "string" ? this.fillStyle : "stripes";
    seen.packs.push(...open.map((x) => ({ x, paint })));
    (fill as () => void).call(this);
  };
  pen.stroke = function () {
    const paint = `${this.strokeStyle}${this.getLineDash().length ? " dashed" : ""}`;
    seen.packs.push(...open.map((x) => ({ x, paint })));
    (stroke as () => void).call(this);
  };
  // Every picture begins with its ground.
  pen.fillRect = function (x, y, w, h) {
    if (typeof this.fillStyle !== "string" && x === 0 && y === 0) {
      seen.packs.length = 0;
      seen.pictures++;
    }
    fillRect.call(this, x, y, w, h);
  };
  Object.assign(window, { seen });
}
type Seen = { seen: { packs: { x: number; paint: string }[]; pictures: number } };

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
    const count = async (weeks: number) => {
      // Both in one step: every picture puts new names on the board, and old ones have no place.
      const { middles, packs } = await page.evaluate(() => ({
        middles: [...document.querySelectorAll<HTMLElement>(".rail span:not(.past)")].map(
          (name) => name.offsetLeft,
        ),
        packs: (window as unknown as Seen).seen.packs,
      }));
      const pitch = middles[1]! - middles[0]!;
      return middles.slice(0, weeks).map((middle) => {
        const here = packs.filter(({ x }) => Math.abs(x - middle) < pitch / 2);
        const paints = Object.entries(Object.groupBy(here, ({ paint }) => paint));
        return Object.fromEntries(paints.map(([paint, all]) => [paint, all!.length]));
      });
    };
    const some = (parts: Record<string, number>) =>
      Object.fromEntries(Object.entries(parts).filter(([, n]) => n > 0));
    const [SOLD, LEFT] = ["#f6faf4", "#a3c7b1"];
    const [HERE, SOON, WISH] = ["#2a5a42", "#2a5a42 dashed", "#0c2419 dashed"];

    const orders = ORDERS.map((units) => units * much);
    const weeks = byHand(shop, demand, shop.rows.indexOf(product), orders);
    for (const units of orders.slice(0, 9)) await order(page, units);
    await page.locator("#units").fill("7");
    expect(await count(12)).toEqual([
      ...weeks.slice(0, 9).map(({ sold, left }) => some({ [SOLD]: sold, [LEFT]: left })),
      some({ [HERE]: weeks[9]!.start }),
      some({ [SOON]: weeks[10]!.arrived }),
      { [WISH]: 7 },
    ]);

    for (const units of orders.slice(9)) await order(page, units);
    await liftFog(page);
    expect(await count(26)).toEqual(
      weeks.map(({ sold, left, missed }) => some({ [SOLD]: sold, [LEFT]: left, stripes: missed })),
    );
    site.close();
  });
}

test("nothing is drawn while nothing changes", async ({ page }) => {
  await page.setViewportSize(DESK);
  await page.addInitScript(watch);
  const site = await serve();
  await page.goto(site.url);
  await order(page, 6);
  const pictures = () => page.evaluate(() => (window as unknown as Seen).seen.pictures);
  await page.waitForTimeout(300);
  const drawn = await pictures();
  await page.waitForTimeout(1000);
  expect(await pictures()).toBe(drawn);
  site.close();
});
