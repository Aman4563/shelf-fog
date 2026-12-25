// Where the order bar and all in it stand, week by week, on many phones: node bar.mjs <dist>
import { join } from "node:path";
import { chromium, firefox, webkit } from "@playwright/test";
import { serve } from "./open.mjs";
const OUT = process.env.OUT ?? "out";
const site = await serve(process.argv[2]);
const SIZES = [[320, 568], [344, 882], [360, 640], [375, 553], [390, 664], [412, 732], [430, 932], [768, 1024], [960, 700], [1280, 720]];
for (const [name, kind] of Object.entries({ firefox, chromium, webkit })) {
  const browser = await kind.launch();
  for (const [width, height] of SIZES) {
    const page = await (await browser.newContext({ viewport: { width, height }, reducedMotion: "reduce" })).newPage();
    await page.goto(site.url);
    await page.waitForFunction(() => /Order/.test(document.querySelector("#go").textContent));
    await page.evaluate(() => document.fonts.ready);
    const state = () => page.evaluate(() => {
      const at = (one) => { const { top, height } = one.getBoundingClientRect(); return `${top.toFixed(1)}+${height.toFixed(1)}`; };
      const parts = Object.fromEntries([".said", ".till", ".till .facts", ".amount", "#ask", ".acts", "#go", ".rest", ".anew"].map((s) => [s, at(document.querySelector(s))]));
      return { scroll: scrollY, ...parts, facts: document.querySelector("#facts").innerText.replace(/\s+/g, " "), ask: document.querySelector("#ask").innerText.replace(/\s+/g, " ") };
    });
    let last = "";
    const note = async (when) => {
      const now = await state();
      const key = JSON.stringify([now["#go"]]);
      if (key !== last) console.log(name, `${width}x${height}`, when, JSON.stringify(now));
      last = key;
    };
    await note("start");
    const ask = () => page.locator("#ask b").textContent();
    for (const units of [12, 8, 100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 14, 14, 14]) {
      const was = await ask();
      await page.locator("#units").fill(String(units));
      await page.locator("#units").press("Enter");
      await page.waitForFunction((was) => document.querySelector("#ask b").textContent !== was, was);
      await page.waitForTimeout(60);
      await note(`after ${units} (${was})`);
    }
    if (width === 320) await page.screenshot({ path: join(OUT, `bar-${name}-1.png`) });
    await page.locator("#rush").click();
    await page.waitForFunction(() => document.querySelector("#go").textContent === "Lift the fog");
    await page.waitForTimeout(300);
    await note("the end");
    if (width === 320) await page.screenshot({ path: join(OUT, `bar-${name}-2.png`) });
    await page.context().close();
  }
  await browser.close();
}
site.close();
