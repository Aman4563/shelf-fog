// The same shelf at the same moment, in the build before and in the one after: node pair.mjs <dist> <name>
import { join } from "node:path";
import { launch, open, order, ORDERS, serve } from "./open.mjs";
const [dist, name] = process.argv.slice(2);
const OUT = process.env.OUT ?? "out";
const site = await serve(dist);
const browser = await launch();
for (const [kind, size] of Object.entries({ 1440: { width: 1440, height: 900 }, 390: { width: 390, height: 664, dpr: 2, phone: true } })) {
  const page = await open(browser, site.url, size);
  await page.screenshot({ path: join(OUT, `${name}-start-${kind}.png`) });
  for (const units of ORDERS.slice(0, 12)) { await order(page, units); await page.clock.runFor(500); }
  await page.waitForTimeout(700);
  await page.screenshot({ path: join(OUT, `${name}-week-12-${kind}.png`) });
  console.log(name, kind, "done");
}
await browser.close();
site.close();
