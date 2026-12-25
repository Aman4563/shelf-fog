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

export async function liftFog(page: Page): Promise<void> {
  await rest(page);
  await page.locator("#go").press("Enter");
  await expect(page.locator("#main")).toHaveClass(/done/);
}

/** All pixels of the picture. */
export const pixels = (page: Page): Promise<string> =>
  page.locator("#view").evaluate((view) => (view as HTMLCanvasElement).toDataURL());

export { bundledDemand };
