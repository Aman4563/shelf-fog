// Pictures of the built page. On throwaway branches only.
import { expect, test } from "@playwright/test";
import { serve } from "../tests/page/site";
import { WAYS } from "../tests/ways";
import { bundledShop } from "../tests/data";

const OUT = process.env.OUT!;
const ROW = process.env.ROW ?? "4-124";
const NAME = process.env.NAME ?? "";
const shop = bundledShop();
const row = shop.rows.indexOf(ROW);
const orders = process.env.ORDERS ? process.env.ORDERS.split(" ").map(Number) : process.env.EACH ? Array<number>(24).fill(Number(process.env.EACH)) : WAYS[process.env.WAY ?? "careful"]!(shop, row);
const SIZES = (process.env.SIZES ?? "1440x900 390x664").split(" ").map((size) => size.split("x").map(Number) as [number, number]);
console.log(orders.join(" "));

for (const [wide, tall] of SIZES) {
  test(`${wide}x${tall}`, async ({ browser }) => {
    const site = await serve();
    const phone = wide < 500;
    const context = await browser.newContext({ viewport: { width: wide, height: tall }, deviceScaleFactor: phone ? 3 : 2, isMobile: phone, hasTouch: phone, forcedColors: null, colorScheme: null });
    const page = await context.newPage();
    page.on("console", (line) => console.log("page says:", line.text()));
    page.on("pageerror", (error) => console.log("page broke:", String(error)));
    await page.goto(`${site.url}?product=${ROW}`);
    await page.locator("#go").getByText(/Order/).waitFor();
    await page.evaluate(() => document.fonts.ready);
    if (process.env.FORCED) {
      console.log("page says:", await page.evaluate(() => `forced ${matchMedia("(forced-colors: active)").matches}, dark ${matchMedia("(prefers-color-scheme: dark)").matches}, body ${getComputedStyle(document.body).backgroundColor} ${getComputedStyle(document.body).color}`));
    }
    const shoot = async (name: string, fullPage = false) => {
      await page.waitForTimeout(500);
      await page.screenshot({ path: `${OUT}/${NAME}${name}-${wide}x${tall}.png`, fullPage });
    };
    await shoot("1-start");
    for (const [i, n] of orders.entries()) {
      await page.locator("#units").fill(String(n));
      await page.locator("#go").click();
      await expect(page.locator("#ask b")).toHaveText(i < 23 ? `Order for week ${i + 4}` : "Half a year is over");
      if (i === 7) await shoot("2-week-9");
    }
    await shoot("3-over");
    await page.locator("#go").click();
    await expect(page.locator("#main")).toHaveClass(/done/);
    if (process.env.PRICE) await page.getByRole("radio", { name: process.env.PRICE }).check();
    await page.waitForTimeout(700);
    await page.evaluate(() => (document.activeElement as HTMLElement).blur());
    await shoot("4-end", true);
    await shoot("4-end-top");
    if (process.env.FORCED) {
      await page.locator(".pair").scrollIntoViewIfNeeded();
      await page.locator(".pair").screenshot({ path: `${OUT}/${NAME}5-pair-${wide}x${tall}.png` });
      await page.locator("#all").scrollIntoViewIfNeeded();
      await shoot("6-all");
    }
    await context.close();
    site.close();
  });
}
