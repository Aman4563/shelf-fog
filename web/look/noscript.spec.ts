import { test } from "@playwright/test";
import { serve } from "../tests/page/site";
test.use({ javaScriptEnabled: false, viewport: { width: 390, height: 844 } });
test("what a browser without scripts makes of the page", async ({ page }) => {
  const site = await serve();
  await page.goto(site.url);
  console.log("noscript children:", await page.locator("noscript").evaluate((one) => [one.childElementCount, getComputedStyle(one).display, one.innerHTML.slice(0, 80)]));
  console.log("scripting media:", await page.evaluate(() => ["none", "enabled", "initial-only"].filter((v) => matchMedia(`(scripting: ${v})`).matches)));
  await page.screenshot({ path: `${process.env.OUT}/noscript.png` });
  site.close();
});
