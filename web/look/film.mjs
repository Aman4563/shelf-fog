// Takes the frames of a film, 30 a second, with a clock that only this script moves on: node film.mjs <dist> <folder> [wide|phone]
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { launch, open, serve } from "./open.mjs";
const [dist, out, kind = "wide"] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const site = await serve(dist);
const browser = await launch();
const page = await open(browser, site.url, kind === "wide" ? { width: 1440, height: 900 } : { width: 390, height: 664, dpr: 2, phone: true });
let frame = 0;
async function roll(seconds) {
  for (let i = 0; i < Math.round(seconds * 30); i++) {
    await page.clock.runFor([33, 33, 34][frame % 3]);
    await page.screenshot({ path: join(out, `f${String(frame++).padStart(4, "0")}.png`) });
  }
}
/** Presses a button and waits for the shop's answer, which comes in its own time. */
async function press(id) {
  const state = () => page.evaluate(() => `${document.querySelector(".rail .now")?.textContent} ${document.querySelector("#main").className}`);
  const before = await state();
  await page.evaluate((id) => document.getElementById(id).click(), id);
  while ((await state()) === before) await page.waitForTimeout(20);
  await page.waitForTimeout(60);
}
await roll(1.2);
await press("go"); // a week passes
await roll(0.8);
await press("go"); // and another one
await roll(0.8);
await press("again"); // until the shelf is empty
await roll(1.9);
await press("rush"); // the rest
await roll(2.2);
await press("go"); // the fog lifts
await roll(4.3);
console.log(`${kind}: ${frame} frames, ${(frame / 30).toFixed(1)} s`);
await browser.close();
site.close();
