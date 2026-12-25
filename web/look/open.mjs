// Opens the built page with a clock that only the script moves on.
import { chromium } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join } from "node:path";
const KINDS = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".txt": "text/plain" };
export async function serve(dist) {
  const server = createServer(({ url = "/" }, answer) => {
    const file = join(dist, new URL(url, "http://here").pathname.replace(/\/$/, "/index.html"));
    if (!existsSync(file)) return void answer.writeHead(404).end();
    answer.writeHead(200, { "content-type": KINDS[extname(file)] ?? "text/plain" }).end(readFileSync(file));
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  return { url: `http://127.0.0.1:${server.address().port}/`, close: () => server.close() };
}
export const launch = () => chromium.launch();
export async function open(browser, url, { width = 1440, height = 900, dpr = 1, phone = false, address = "", reduced = false, clock = true } = {}) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: dpr, isMobile: phone, hasTouch: phone, reducedMotion: reduced ? "reduce" : "no-preference" });
  const page = await context.newPage();
  page.on("pageerror", (error) => console.log("PAGE ERROR", String(error)));
  page.on("console", (line) => line.type() === "error" && console.log("CONSOLE", line.text()));
  if (clock) { await page.clock.install({ time: 0 }); await page.clock.pauseAt(1000); }
  await page.goto(url + address);
  await page.waitForFunction(() => /Order|Lift/.test(document.querySelector("#go").textContent));
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(250);
  return page;
}
export async function order(page, units) {
  const now = await page.locator("#ask b").textContent();
  await page.locator("#units").fill(String(units));
  await page.locator("#units").press("Enter");
  await page.waitForFunction((was) => document.querySelector("#ask b").textContent !== was, now);
}
export const ORDERS = [12, 0, 25, 6, 9, 14, 30, 0, 8, 12, 12, 3, 18, 20, 5, 5, 16, 11, 0, 13, 22, 9, 12, 10];
