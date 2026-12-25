import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { launch, open, order, ORDERS, serve } from "./open.mjs";
const OUT = process.env.OUT ?? "out";
mkdirSync(OUT, { recursive: true });
const site = await serve(process.argv[2] ?? "dist");
const browser = await launch();
const shot = async (page, name, full = false) => { await page.screenshot({ path: join(OUT, `${name}.png`), fullPage: full }); console.log("shot", name); };
const scene = async (page, name) => { await page.locator("#scene").screenshot({ path: join(OUT, `${name}.png`) }); console.log("shot", name); };
for (const [kind, size] of Object.entries({ wide: { width: 1440, height: 900 }, phone: { width: 390, height: 664, dpr: 2, phone: true } })) {
  const page = await open(browser, site.url, size);
  await shot(page, `${kind}-1-start`);
  await page.clock.runFor(6000);
  await shot(page, `${kind}-1-start-6s`);
  for (const units of ORDERS.slice(0, 8)) { await order(page, units); await page.clock.runFor(450); }
  await page.waitForTimeout(600);
  await shot(page, `${kind}-2-week-8`);
  await order(page, 8);
  for (const ms of [60, 60, 60, 60, 60, 60, 60]) { await page.clock.runFor(ms); await scene(page, `${kind}-3-week-9-at-${String(await page.evaluate(() => Math.round(performance.now()))).slice(-3)}`); }
  await order(page, 12);
  await page.clock.runFor(200);
  await scene(page, `${kind}-3-week-10-at-200`);
  await page.clock.runFor(300);
  for (const units of ORDERS.slice(10)) { await order(page, units); }
  await page.clock.runFor(2000);
  await page.waitForTimeout(600);
  await shot(page, `${kind}-4-over`);
  await page.locator("#go").press("Enter");
  await page.waitForFunction(() => document.querySelector("#main").classList.contains("done"));
  await page.waitForTimeout(500);
  for (const [i, ms] of [200, 400, 600, 600, 600, 600, 400, 200].entries()) { await page.clock.runFor(ms); await shot(page, `${kind}-5-lift-${i + 1}`); }
  await page.clock.runFor(100);
  await shot(page, `${kind}-6-end`);
  await shot(page, `${kind}-6-end-whole`, true);
  await page.context().close();
}
for (const [width, height] of [[1280, 720], [1366, 657], [960, 700], [768, 1024], [320, 568]]) {
  const page = await open(browser, site.url, { width, height, phone: width < 700 });
  await shot(page, `size-${width}x${height}`);
  const { go, room, words } = await page.evaluate(() => ({ go: document.querySelector("#go").getBoundingClientRect().bottom, room: document.querySelector(".room").offsetHeight, words: document.querySelector("#words").offsetHeight }));
  console.log(`${width}x${height}: button ends at ${go.toFixed(0)}, room ${room}, words ${words}`);
  await page.context().close();
}
// Narrow spaces: what the font takes away around a space, at 1000 px so that nothing is rounded.
{
  const page = await open(browser, site.url, {});
  console.log(JSON.stringify(await page.evaluate(() => {
    const pen = document.createElement("canvas").getContext("2d");
    const out = {};
    for (const weight of [400, 640]) for (const stretch of ["normal", "extra-condensed", "condensed"]) {
      pen.font = `${weight} 1000px Archivo`;
      pen.fontStretch = stretch;
      const w = (t) => pen.measureText(t).width;
      const one = out[`${weight} ${stretch}`] = { space: w(" "), n: w("n"), between: w("n n") - 2 * w("n") };
      for (const pair of ["k a", "t a", "e y", "d b", "n Y", "y s", "r v", "s a", "a w", "f t", "T a", "w o", ", t", ". T", "t o"]) one[pair] = +(w(pair) - w(pair[0]) - w(pair[2])).toFixed(1);
    }
    return out;
  })));
  await page.context().close();
}
await browser.close();
site.close();
