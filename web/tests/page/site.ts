/** The built page on a small server of its own, and what a visitor does with it. */
import { test as base, expect, type Page } from "@playwright/test";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { extname, join } from "node:path";

import type { DemandData } from "../../src/engine/game";
import { bundledDemand, ROOT } from "../data";

export const DIST = join(ROOT, "web/dist");
const KINDS: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".svg": "image/svg+xml",
  ".txt": "text/plain; charset=utf-8",
  ".woff2": "font/woff2",
};

/** What a file is replaced by. Null takes it away. */
export type Change = (text: string) => string | null;

export interface Site {
  url: string;
  close(): void;
}

/** `changes` go by a pattern for the file's name. */
export async function serve(changes: Record<string, Change> = {}): Promise<Site> {
  const server = createServer(({ url = "/" }, answer) => {
    const name = new URL(url, "http://here").pathname.replace(/\/$/, "/index.html");
    const file = join(DIST, name);
    if (!file.startsWith(DIST) || !existsSync(file)) return void answer.writeHead(404).end();
    const change = Object.entries(changes).find(([pattern]) => RegExp(pattern).test(name))?.[1];
    const body = change ? change(readFileSync(file, "utf8")) : readFileSync(file);
    if (body === null) return void answer.writeHead(404).end();
    answer.writeHead(200, { "content-type": KINDS[extname(file)]! }).end(body);
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  const { port } = server.address() as AddressInfo;
  return { url: `http://127.0.0.1:${port}/`, close: () => server.close() };
}

/** The built file with such a name, without its hash: `built("index.js")`. */
export function built(plain: string): string {
  const folder = join(DIST, "assets");
  const [start, end] = plain.split(".");
  const name = readdirSync(folder).find((one) => one.startsWith(`${start}-`) && one.endsWith(`.${end}`));
  if (!name) throw new Error(`the build has no ${plain}`);
  return readFileSync(join(folder, name), "utf8");
}

const integrity = async (text: string) => {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return `sha256-${Buffer.from(hash).toString("base64")}`;
};

/** The same page, but people want something else. The worker is told to expect the other file. */
export async function serveWith(wanted: number[][]): Promise<Site> {
  const was = built("demand.json");
  const is = JSON.stringify({ wanted } satisfies DemandData);
  const [old, fresh] = [await integrity(was), await integrity(is)];
  return serve({
    "/demand-": () => is,
    "/worker-": (code) => {
      if (!code.includes(old)) throw new Error("the worker doesn't hold the hash of the demand");
      return code.replace(old, fresh);
    },
  });
}

export const PHONE = { width: 390, height: 664 };
export const DESK = { width: 1440, height: 900 };

interface Fixtures {
  /** Opens the page and fails the test later if it complained or asked another address. */
  open: (address?: string, site?: Site) => Promise<Page>;
}

export const test = base.extend<Fixtures>({
  open: async ({ page }, use) => {
    const complaints: string[] = [];
    const sites: Site[] = [];
    let here = "";
    page.on("console", (line) => line.type() === "error" && complaints.push(line.text()));
    page.on("pageerror", (error) => complaints.push(String(error)));
    page.on("request", (request) => {
      if (!request.url().startsWith(here)) complaints.push(`asked for ${request.url()}`);
    });
    await use(async (address = "", site) => {
      const one = site ?? (await serve());
      sites.push(one);
      here = one.url;
      await page.goto(one.url + address);
      await expect(page.locator("#go")).toHaveText(/^(Order \d+|Lift the fog)$/);
      await page.evaluate(() => document.fonts.ready);
      return page;
    });
    for (const site of sites) site.close();
    expect(complaints).toEqual([]);
  },
});
export { expect };

/** Orders by keyboard, as in the number field, and waits until the week is over. */
export async function order(page: Page, units: number): Promise<void> {
  const week = Number((await page.locator("#ask b").textContent())!.match(/\d+/)![0]) - 2;
  const field = page.locator("#units");
  await field.fill(String(units));
  await field.press("Enter");
  if (week < 24) await expect(page.locator("#ask")).toContainText(`Order for week ${week + 3}`);
  else await expect(page.locator("#go")).toHaveText("Lift the fog");
}

export async function playAll(page: Page, orders: number[]): Promise<void> {
  for (const units of orders) await order(page, units);
}

/** The button was for orders until a moment ago, so for half a second it does nothing. */
export const rest = (page: Page) => page.waitForTimeout(550);

/** Lifts the fog, and ends the film with a key, as a visitor can. */
export async function liftFog(page: Page): Promise<void> {
  await rest(page);
  await page.locator("#go").press("Enter");
  await expect(page.locator("#main")).toHaveClass(/done/);
  await page.keyboard.press("Escape");
  await expect(page.locator(".old")).toHaveCount(0);
}

/** All pixels of the picture, layer by layer from the lowest to the one on top. */
export const pixels = (page: Page): Promise<Record<"ground" | "view" | "mist" | "plan", string>> =>
  page.locator(".scene > canvas").evaluateAll(
    (layers) =>
      Object.fromEntries(layers.map((layer) => [layer.id, (layer as HTMLCanvasElement).toDataURL()])) as never,
  );

/** Gives the page `whole()`: its picture as it is seen, with all layers on one canvas. */
export function whole(): void {
  Object.assign(window, {
    whole() {
      const scene = document.querySelector("#scene")!.getBoundingClientRect();
      const dots = Math.min(devicePixelRatio, 2);
      const all = document.createElement("canvas");
      [all.width, all.height] = [scene.width * dots, scene.height * dots];
      const pen = all.getContext("2d", { willReadFrequently: true })!;
      for (const layer of document.querySelectorAll<HTMLCanvasElement>(".scene > canvas")) {
        const { left, top, width, height } = layer.getBoundingClientRect();
        pen.drawImage(layer, (left - scene.left) * dots, (top - scene.top) * dots, width * dots, height * dots);
      }
      return { pen, dots };
    },
  });
}
export type Whole = { whole(): { pen: CanvasRenderingContext2D; dots: number } };

/**
 * Opens a page whose time only the test moves on: `await page.clock.runFor(200)`. The shop answers as
 * fast as ever, because a worker has a clock of its own.
 */
export async function openStill(page: Page, url: string, button = /^(Order \d+|Lift the fog)$/): Promise<void> {
  await page.clock.install({ time: 0 });
  await page.clock.pauseAt(1000);
  await page.goto(url);
  await expect(page.locator("#go")).toHaveText(button);
  await page.evaluate(() => document.fonts.ready);
  await seen(page);
  // Every visit begins some milliseconds earlier or later. From here on all of them have the same time.
  await page.clock.runFor(160 - (await page.evaluate(() => performance.now())));
}

/** Waits until the browser has told the page what is in sight. It does so in its own time. */
export const seen = (page: Page): Promise<void> =>
  page.evaluate(
    () =>
      new Promise<void>((done) => {
        const eye = new IntersectionObserver(() => {
          eye.disconnect();
          done();
        });
        eye.observe(document.querySelector("#scene")!);
      }),
  );

export { bundledDemand };

/** Any key ends a film at once. The picture is then as it stays. */
export const ended = (page: Page) => page.keyboard.press("Escape");

interface Drawn {
  layer: string;
  x: number;
  y: number;
  paint: string;
}
/** Keeps a list of the packs that are to be seen now, and counts all that is drawn on any layer. */
export function watch(): void {
  const watched = { packs: [] as Drawn[], strokes: 0, fogs: 0 };
  let open: { x: number; y: number }[] = [];
  const pen = CanvasRenderingContext2D.prototype;
  const { beginPath, clearRect, fill, fillRect, putImageData, roundRect, stroke } = pen;
  const add = (layer: string, paint: string) => {
    watched.strokes++;
    watched.packs.push(...open.map((at) => ({ layer, ...at, paint })));
  };
  /** Whatever lay there is gone. */
  const gone = (layer: string, x: number, y: number, w: number, h: number) => {
    watched.strokes++;
    const there = (one: Drawn) => one.x > x && one.x < x + w && one.y > y && one.y < y + h;
    watched.packs = watched.packs.filter((one) => one.layer !== layer || !there(one));
  };
  pen.beginPath = function () {
    open = [];
    beginPath.call(this);
  };
  pen.roundRect = function (x, y, w, h, r) {
    open.push({ x: x + w / 2, y: y + h / 2 });
    roundRect.call(this, x, y, w, h, r);
  };
  pen.fill = function () {
    add(this.canvas.id, typeof this.fillStyle === "string" ? this.fillStyle : "stripes");
    (fill as () => void).call(this);
  };
  pen.stroke = function () {
    add(this.canvas.id, `${this.strokeStyle}${this.getLineDash().length ? " dashed" : ""}`);
    (stroke as () => void).call(this);
  };
  // A week is drawn again on its own piece of ground.
  pen.fillRect = function (x, y, w, h) {
    gone(this.canvas.id, x, y, w, h);
    fillRect.call(this, x, y, w, h);
  };
  pen.clearRect = function (x, y, w, h) {
    gone(this.canvas.id, x, y, w, h);
    // A layer that moves along with the weeks is cleared as a whole, with all that it showed elsewhere.
    const { a, d, e, f } = this.getTransform();
    const complete = Math.max(x * a + e, y * d + f) < 0.01 && w * a > this.canvas.width - 0.01 && h * d > this.canvas.height - 0.01;
    if (complete) watched.packs = watched.packs.filter(({ layer }) => layer !== this.canvas.id);
    clearRect.call(this, x, y, w, h);
  };
  pen.putImageData = function (...all: unknown[]) {
    watched.strokes++;
    watched.fogs++;
    (putImageData as (...all: unknown[]) => void).apply(this, all);
  };
  Object.assign(window, { watched });
}
type Watched = { watched: { packs: Drawn[]; strokes: number; fogs: number } };

export const strokes = (page: Page): Promise<number> =>
  page.evaluate(() => (window as unknown as Watched).watched.strokes);
/** How many pictures of the fog were drawn so far. */
export const fogs = (page: Page): Promise<number> =>
  page.evaluate(() => (window as unknown as Watched).watched.fogs);

/** For each of the first `weeks` weeks of a wide page: how many packs are to be seen in each paint. */
export async function packs(page: Page, weeks: number): Promise<Record<string, number>[]> {
  // Both in one step: every new week puts new names on the board, and old ones have no place.
  const { middles, packs } = await page.evaluate(() => ({
    middles: [...document.querySelectorAll<HTMLElement>(".rail span:not(.past)")].map(
      (name) => name.offsetLeft,
    ),
    packs: (window as unknown as Watched).watched.packs,
  }));
  const pitch = middles[1]! - middles[0]!;
  return middles.slice(0, weeks).map((middle) => {
    const here = packs.filter(({ x }) => Math.abs(x - middle) < pitch / 2);
    const paints = Object.entries(Object.groupBy(here, ({ paint }) => paint));
    return Object.fromEntries(paints.map(([paint, all]) => [paint, all!.length]));
  });
}
