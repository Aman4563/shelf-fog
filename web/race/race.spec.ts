// The page draws itself again on every frame. How often does each way of reading get labels without a place?
import { expect, test } from "@playwright/test";
import { liftFog, order, serve } from "../tests/page/site";
test("two steps against one", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const site = await serve();
  await page.goto(site.url);
  await expect(page.locator("#go")).toHaveText(/^Order \d+$/);
  for (let i = 0; i < 24; i++) await order(page, 10);
  await liftFog(page);
  await page.evaluate(() => {
    let n = 0;
    const again = () => {
      document.getElementById("scene")!.style.paddingBottom = `${++n % 2}px`;
      requestAnimationFrame(again);
    };
    again();
  });
  const bad = (places: number[]) => places.length !== 26 || places.every((x) => x === 0);
  let [two, one] = [0, 0];
  for (let i = 0; i < 300; i++) {
    if (bad(await page.locator(".rail span:not(.past)").evaluateAll((all) => all.map((n) => (n as HTMLElement).offsetLeft)))) two++;
    if (bad(await page.evaluate(() => [...document.querySelectorAll<HTMLElement>(".rail span:not(.past)")].map((n) => n.offsetLeft)))) one++;
  }
  console.log(`of 300 reads without a place: in two steps ${two}, in one step ${one}`);
  site.close();
});
