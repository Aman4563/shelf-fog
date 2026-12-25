// Where in the box of each word the picture isn't even, and a picture of it.
import { test } from "@playwright/test";
import { order } from "../tests/page/site";
import { serve } from "../tests/page/site";

for (const [wide, tall] of [[390, 664], [1440, 900]] as const) {
  test(`${wide}x${tall}`, async ({ browser, browserName }) => {
    const site = await serve();
    const page = await (await browser.newContext({ viewport: { width: wide, height: tall } })).newPage();
    await page.goto(site.url);
    await page.locator("#go").getByText(/Order/).waitFor();
    await page.evaluate(() => document.fonts.ready);
    const look = async (name: string) => {
      const said = await page.evaluate(() => {
        const view = document.querySelector<HTMLCanvasElement>("#view")!;
        const pen = view.getContext("2d")!;
        const [at, dots] = [view.getBoundingClientRect(), view.width / view.clientWidth];
        const light = (c: Iterable<number>) => [...c].slice(0, 3).map((p) => p / 255).map((p) => (p <= 0.04045 ? p / 12.92 : ((p + 0.055) / 1.055) ** 2.4)).reduce((a, p, i) => a + p * [0.2126, 0.7152, 0.0722][i]!, 0);
        return [...document.querySelectorAll<HTMLElement>(".mark, .what, .banner, #head, .lead")].filter((p) => p.offsetHeight > 0).map((part) => {
          const box = part.getBoundingClientRect();
          const [x, y, w, h] = [box.left - at.left, box.top - at.top, box.width, box.height].map((n) => Math.round(n * dots)) as [number, number, number, number];
          const { data } = pen.getImageData(x, y, w, h);
          const rows: string[] = [];
          let brightest = 0;
          for (let i = 0; i < data.length; i += 4) brightest = Math.max(brightest, light(data.subarray(i, i + 3)));
          for (let row = 0; row < h; row++) {
            let [worst, where] = [1, 0];
            for (let column = 0; column < w; column++) {
              const ratio = (brightest + 0.05) / (light(data.subarray(4 * (row * w + column), 4 * (row * w + column) + 3)) + 0.05);
              if (ratio > worst) [worst, where] = [ratio, column];
            }
            if (worst > 1.01) rows.push(`${row}/${h}: ${worst.toFixed(3)} at ${where}/${w}`);
          }
          return `${part.textContent!.slice(0, 20)} | box ${box.top.toFixed(1)}-${box.bottom.toFixed(1)}, ${dots} dots | ${rows.slice(0, 12).join("; ") || "even"}`;
        });
      });
      console.log(`${browserName} ${wide} ${name}\n   ${said.join("\n   ")}`);
      await page.screenshot({ path: `${process.env.OUT}/${browserName}-${wide}-${name}.png` });
    };
    await look("start");
    for (let week = 0; week < 6; week++) await order(page, 0);
    await page.evaluate(() => scrollTo(0, 0));
    await look("after-six");
    site.close();
  });
}
