/** When something breaks, the page says so in a plain sentence and offers a way on. */
import type { Page } from "@playwright/test";

import { bundledShop } from "../data";
import { byHand } from "../ways";
import { bundledDemand, expect, order, serve, test, type Change } from "./site";

const shop = bundledShop();
const weeks = byHand(shop, bundledDemand(), shop.rows.indexOf("4-124"), Array<number>(24).fill(10));

const trouble = (page: Page) => page.getByRole("alert");
async function neverEmpty(page: Page): Promise<void> {
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("heading", { name: "One shelf is a story, not a proof." })).toBeVisible();
  await expect(page.locator("#form")).toBeHidden();
}

const FILES: [string, string, Change, string][] = [
  ["the worker is missing", "/worker-", () => null, "The shop couldn’t open in this browser."],
  [
    "the worker is broken",
    "/worker-",
    (code) => code.slice(0, -200),
    "The shop couldn’t open in this browser.",
  ],
  [
    "the demand is missing",
    "/demand-",
    () => null,
    "The sales file is missing, or it isn’t the one that this page was made for.",
  ],
  [
    "the demand has changed by one unit",
    "/demand-",
    (text) => text.replace(/,(\d+)\]\]/, (_, n: string) => `,${Number(n) + 1}]]`),
    "The sales file is missing, or it isn’t the one that this page was made for.",
  ],
  [
    "the past sales have changed",
    "/shop-",
    (text) => text.replace('"weeksPlayed":26', '"weeksPlayed":25'),
    "The sales file is missing, or it isn’t the one that this page was made for.",
  ],
  [
    "what the planners know is missing",
    "/study-",
    () => null,
    "The sales file is missing, or it isn’t the one that this page was made for.",
  ],
  [
    "what the planners know has changed in one last digit",
    "/study-",
    (text) => text.replace(/\d(?=\],"levels")/, (n) => String(Number(n) ^ 1)),
    "The sales file is missing, or it isn’t the one that this page was made for.",
  ],
];
for (const [name, file, change, sentence] of FILES) {
  test(`if ${name}, the page says so, and a second try can work`, async ({ page }) => {
    let broken = true;
    const site = await serve({
      [file]: (text) => {
        if (!broken) return text;
        const other = change(text);
        expect(other).not.toBe(text);
        return other;
      },
    });
    await page.goto(site.url);
    await expect(trouble(page)).toContainText(sentence);
    await neverEmpty(page);
    broken = false;
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.locator("#go")).toHaveText("Order 12");
    await expect(trouble(page)).toBeHidden();
    await order(page, 10);
    site.close();
  });
}

test("a browser without workers gets a sentence too", async ({ page }) => {
  await page.addInitScript(() => Reflect.deleteProperty(window, "Worker"));
  const site = await serve();
  await page.goto(site.url);
  await expect(trouble(page)).toContainText("The shop couldn’t open in this browser.");
  await neverEmpty(page);
  await expect(trouble(page).getByRole("link", { name: "how it works" })).toBeVisible();
  site.close();
});

test("without its styles the page still runs, and the picture comes with them", async ({ page }) => {
  // Safari runs the script without waiting for the style sheet, so each visit there starts like this.
  let missing = true;
  const site = await serve({ "\\.css$": (text) => (missing ? null : text) });
  const wrong: string[] = [];
  page.on("pageerror", (error) => wrong.push(String(error)));
  await page.goto(site.url);
  await order(page, 10);
  await expect(page.locator("#said")).toContainText(`Week 1: ${weeks[0]!.sold} sold`);
  const height = () => page.locator("#view").evaluate((view) => (view as HTMLCanvasElement).height);
  expect(await height()).toBe(150); // what a canvas has by itself: nothing was measured or drawn

  missing = false;
  await page.evaluate(() => {
    const old = document.querySelector<HTMLLinkElement>("link[rel=stylesheet]")!;
    const styles = Object.assign(document.createElement("link"), { rel: "stylesheet", href: `${old.href}?` });
    old.replaceWith(styles);
  });
  await expect.poll(height).toBeGreaterThan(300);
  await expect(page.locator(".rail span").first()).toBeVisible();
  await order(page, 10);
  expect(wrong).toEqual([]);
  site.close();
});

test("if the page's own script is missing, a sentence comes up by itself", async ({ page }) => {
  const site = await serve({ "/index-.*js$": () => null });
  await page.goto(site.url);
  const late = page.locator(".late");
  await expect(late).toBeHidden();
  // It waits for 12 seconds. A test needn't.
  await late.evaluate((one) => one.getAnimations().forEach((wait) => wait.finish()));
  await expect(late).toContainText("It takes longer than it should.");
  await expect(late.getByRole("link", { name: "Load the page again" })).toBeVisible();
  await neverEmpty(page);
  site.close();
});

test.describe("without scripts", () => {
  test.use({ javaScriptEnabled: false });
  test("the page still tells what it is", async ({ page }) => {
    const site = await serve();
    await page.goto(site.url);
    const sentence = page.locator("noscript p");
    await expect(sentence).toBeVisible();
    expect(await sentence.innerText()).toContain("runs in your browser, so it needs JavaScript.");
    await neverEmpty(page);
    site.close();
  });
});

/** Lets a test put workers to sleep: `sleeping` holds how many of the workers so far hear nothing. */
function sleepy(): void {
  const state = { started: 0, sleeping: 0 };
  const Real = window.Worker;
  window.Worker = class extends Real {
    number = ++state.started;
    override postMessage(message: unknown): void {
      if (this.number > state.sleeping) super.postMessage(message);
    }
  };
  Object.assign(window, { workers: state });
}
const sleep = (page: Page, workers: number) =>
  page.evaluate((n) => {
    (window as unknown as { workers: { sleeping: number } }).workers.sleeping = n;
  }, workers);

test("a worker that died in a sleeping tab is replaced, and no order is lost", async ({ page }) => {
  await page.clock.install();
  await page.addInitScript(sleepy);
  const site = await serve();
  await page.goto(site.url);
  await expect(page.locator("#go")).toHaveText("Order 12");
  for (let week = 0; week < 3; week++) await order(page, 10);

  await sleep(page, 1);
  await page.locator("#go").click();
  await page.clock.runFor(5_100);
  await expect(page.locator("#ask")).toContainText("Order for week 7");
  await expect(page.locator("#said")).toContainText(`Week 4: ${weeks[3]!.sold} sold`);
  await expect(trouble(page)).toBeHidden();
  site.close();
});

test("if no worker answers any more, the orders are kept and the game goes on later", async ({
  page,
}) => {
  await page.clock.install();
  await page.addInitScript(sleepy);
  const site = await serve();
  await page.goto(site.url);
  await expect(page.locator("#go")).toHaveText("Order 12");
  for (let week = 0; week < 3; week++) await order(page, 10);

  await sleep(page, 99);
  await page.locator("#go").click();
  await page.clock.runFor(5_100);
  await page.clock.runFor(10_100);
  await expect(trouble(page)).toContainText("The shop stopped answering. Your 4 orders are kept.");
  await neverEmpty(page);
  await sleep(page, 0);
  await page.getByRole("button", { name: "Go on" }).click();
  await expect(page.locator("#ask")).toContainText("Order for week 7");
  await expect(page.locator("#said")).toContainText(`Week 4: ${weeks[3]!.sold} sold`);
  site.close();
});

test("a browser that keeps nothing still runs the shop", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "sessionStorage", {
      get() {
        throw new DOMException("not allowed", "SecurityError");
      },
    });
  });
  const site = await serve();
  await page.goto(site.url);
  await order(page, 10);
  await order(page, 10);
  await expect(page.locator("#said")).toContainText("Week 2:");
  site.close();
});
