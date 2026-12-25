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
    const context = await browser.newContext({ viewport: { width: wide, height: tall }, deviceScaleFactor: phone ? 3 : 2, isMobile: phone, hasTouch: phone });
    const page = await context.newPage();
    page.on("console", (line) => console.log("page says:", line.text()));
    page.on("pageerror", (error) => console.log("page broke:", String(error)));
    await page.goto(`${site.url}?product=${ROW}`);
    await page.locator("#go").getByText(/Order/).waitFor();
    await page.evaluate(() => document.fonts.ready);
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
    if (process.env.FORCED) {
      for (const colorScheme of ["light", "dark"] as const) {
        await page.emulateMedia({ forcedColors: "active", colorScheme });
        const said = await page.locator(".half").evaluateAll((all) => all.map((half) => {
          const of = (one: Element | null, before?: string) => { const s = getComputedStyle(one!, before); return `${s.color} | ${s.backgroundColor} | ${s.backgroundImage.slice(0, 30)} | ${s.fill}`; };
          return [of(half), of(half.querySelector(".zero")), of(half.querySelector(".came")), of(half.querySelector(".line"), "::before")].join("\n    ");
        }));
        console.log("page says:", colorScheme, said.join("\n  "));
        await shoot(`5-${colorScheme}`, true);
      }
      await context.close();
      site.close();
      return;
    }
    await shoot("4-end", true);
    await shoot("4-end-top");
    await context.close();
    site.close();
  });
}
