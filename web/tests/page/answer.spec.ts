/** The page answers while it moves, on a processor slowed 4 times. Only Chromium can be slowed. */
import { DESK, expect, PHONE, serve, test } from "./site";

for (const [name, viewport] of Object.entries({ "wide page": DESK, phone: PHONE })) {
  test(`a click during any movement shows its effect within a tenth of a second on a ${name}`, async ({
    browser,
  }) => {
    const page = await (await browser.newContext({ viewport, deviceScaleFactor: 2 })).newPage();
    const site = await serve();
    await page.goto(site.url);
    await expect(page.locator("#go")).toHaveText("Order 12");
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
    /** Milliseconds from a click until the page says what `right` waits for, and that is on the screen. */
    const wait = (id: string, where: string, right: string) =>
      page.evaluate(
        async ([id, where, right]) => {
          const start = performance.now();
          document.getElementById(id!)!.click();
          const said = () => document.querySelector(where!)!.textContent!.includes(right!);
          while (!said()) await new Promise((done) => setTimeout(done));
          await new Promise((done) => requestAnimationFrame(() => setTimeout(done)));
          return Math.round(performance.now() - start);
        },
        [id, where, right],
      );
    const waits: Record<string, number> = {};
    await page.waitForTimeout(500);
    waits["while the fog drifts"] = await wait("more", "#go", "Order 13");
    await wait("go", "#ask", "week 4");
    await page.waitForTimeout(100);
    waits["while a week passes"] = await wait("go", "#ask", "week 5");
    await page.waitForTimeout(500);
    await page.evaluate(() => document.getElementById("rush")!.click());
    await page.waitForTimeout(600);
    waits["while many weeks pass"] = await wait("less", "#go", "Lift the fog");
    await page.waitForTimeout(700);
    await page.evaluate(() => document.getElementById("go")!.click());
    await page.waitForTimeout(1200);
    waits["while the fog lifts"] = await page.evaluate(async () => {
      const start = performance.now();
      document.getElementById("scene")!.click();
      while (document.querySelector(".old")) await new Promise((done) => setTimeout(done));
      await new Promise((done) => requestAnimationFrame(() => setTimeout(done)));
      return Math.round(performance.now() - start);
    });
    console.log(`milliseconds from a click to its effect on a ${name}:`, JSON.stringify(waits));
    for (const [when, ms] of Object.entries(waits)) expect(ms, when).toBeLessThanOrEqual(100);
    site.close();
  });
}
