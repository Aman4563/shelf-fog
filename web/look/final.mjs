// The pictures that are handed over: node final.mjs <dist>
import { join } from "node:path";
import { launch, open, order, ORDERS, serve } from "./open.mjs";
const OUT = process.env.OUT ?? "out";
const site = await serve(process.argv[2]);
const browser = await launch();
for (const [kind, size] of Object.entries({ 1440: { width: 1440, height: 900, dpr: 2 }, 390: { width: 390, height: 664, dpr: 3, phone: true } })) {
  const page = await open(browser, site.url, size);
  const shot = (name) => page.screenshot({ path: join(OUT, `${name}-${kind}.png`) });
  await page.clock.runFor(1500);
  await shot("1-the-start");
  for (const units of ORDERS.slice(0, 8)) { await order(page, units); await page.clock.runFor(700); }
  await page.waitForTimeout(700); // the page scrolls gently, in its own time
  await order(page, ORDERS[8]);
  await page.clock.runFor(200);
  await shot("2-a-week-half-passed");
  for (const units of ORDERS.slice(9)) { await order(page, units); await page.clock.runFor(700); }
  await page.clock.runFor(2000);
  await page.locator("#go").press("Enter");
  await page.waitForFunction(() => document.querySelector("#main").classList.contains("done"));
  for (let i = 0; i < 6; i++) { await page.clock.runFor(16); await page.waitForTimeout(120); } // until the page has scrolled up
  await page.clock.runFor(1200 - 96);
  await shot("3-the-fog-lifts-one-third");
  await page.clock.runFor(1200);
  await shot("4-the-fog-lifts-two-thirds");
  await page.clock.runFor(1400);
  await shot("5-the-end");
  await page.locator("#others").evaluate((others) => others.scrollIntoView({ behavior: "instant", block: "start" }));
  await page.waitForTimeout(400);
  await shot("6-another-shelf");
  console.log(kind, "done");
  await page.context().close();
}
await browser.close();
site.close();
