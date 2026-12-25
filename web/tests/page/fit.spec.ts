/** Every size, every kind of sight, and little to load. */
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { bundledDemand, bundledShop, bundledStudy } from "../data";
import {
  built,
  DESK,
  DIST,
  ended,
  expect,
  liftFog,
  order,
  PHONE,
  serve,
  test,
  whole,
  type Whole,
} from "./site";

const tooWide = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

for (const width of [320, 390, 768, 960, 1440, 1920]) {
  test(`nothing sticks out sideways at ${width}`, async ({ open, page }) => {
    await page.setViewportSize({ width, height: 700 });
    await open("?product=60-23"); // the product with the largest numbers
    await page.locator("#table summary").click();
    expect(await tooWide(page)).toBe(0);
    for (let week = 0; week < 5; week++) await order(page, week * 30);
    expect(await tooWide(page)).toBe(0);
    await page.locator("#rush").click();
    await expect(page.locator("#go")).toHaveText("Lift the fog");
    await liftFog(page);
    await page.locator(".judged summary").click();
    expect(await tooWide(page)).toBe(0);
  });
}

for (const width of [320, 390, 600, 960, 1100, 1280, 1440]) {
  test(`the mark of a sold-out week stays in its week at ${width}, whatever its number`, async ({
    open,
    page,
  }) => {
    await page.setViewportSize({ width, height: 700 });
    for (const [product, units] of [["60-23", 40], ["60-23", 120], ["4-124", 9]] as const) {
      await open(`?product=${product}`);
      await order(page, 0);
      await order(page, 0);
      await page.locator("#units").fill(String(units));
      await page.locator("#rush").click();
      await expect(page.locator("#go")).toHaveText("Lift the fog");
      const wide = await page.evaluate(() => {
        const names = [...document.querySelectorAll<HTMLElement>(".rail span:not(.past)")];
        const pitch = names[1]!.offsetLeft - names[0]!.offsetLeft;
        const marks = [...document.querySelectorAll<HTMLElement>("#marks span")];
        return marks.map((mark) => ({ text: mark.innerText, over: mark.offsetWidth - pitch }));
      });
      expect(wide.length).toBeGreaterThan(1);
      expect(wide.filter(({ over }) => over > 1)).toEqual([]);
      await expect(page.locator("#key")).toBeVisible({ visible: !wide[0]!.text.includes("wanted") });
    }
  });
}

for (const viewport of [PHONE, { width: 320, height: 568 }]) {
  test.describe(`on a phone of ${viewport.width} by ${viewport.height}`, () => {
    test.use({ viewport, hasTouch: true, isMobile: true });

    test("all that an order needs is in sight before the first one, and the week after each", async ({
      open,
    }) => {
      const page = await open();
      for (const id of ["#head", "#facts", "#prices", "#ask", "#go"]) {
        await expect(page.locator(id)).toBeInViewport({ ratio: 1 });
      }
      await expect(page.locator("#facts")).toHaveText("On the shelf19Arrives now12Next week12");
      await expect(page.locator("#ask")).toContainText("Before you: about 12 a week.");
      const free = async () => {
        const [bar, said, board] = await page.evaluate(() => {
          // The board with the coming week, or the last one when no week is to come.
          const now = document.querySelector(".rail .now")?.parentElement;
          const board = now ?? [...document.querySelectorAll(".rail")].at(-1)!;
          return [document.querySelector("#till")!, document.querySelector("#said")!, board].map((one) => {
            const { top, bottom } = one.getBoundingClientRect();
            return { top, bottom };
          });
        });
        expect(bar!.bottom).toBeLessThanOrEqual(viewport.height + 1);
        expect(said!.bottom).toBeLessThanOrEqual(bar!.top);
        expect(board!.top - 60, "the packs on that board").toBeGreaterThanOrEqual(0);
      };
      for (let week = 0; week < 6; week++) {
        await order(page, 5);
        await expect(free).toPass();
      }
      await page.locator("#again").click();
      await expect(free).toPass();
      await page.locator("#rush").click();
      await expect(page.locator("#go")).toHaveText("Lift the fog");
      await expect(free).toPass();
    });

    test("what a finger must hit is large enough", async ({ open }) => {
      const page = await open();
      for (const id of ["less", "units", "more", "go", "again"]) {
        const box = (await page.locator(`#${id}`).boundingBox())!;
        expect(Math.min(box.width, box.height), id).toBeGreaterThanOrEqual(44);
      }
    });
  });
}

test("a space is as wide after one letter as after another, or words would run together", async ({ open }) => {
  const page = await open();
  const narrow = await page.evaluate(async () => {
    await document.fonts.ready;
    const probe = document.querySelector("#said")!.appendChild(document.createElement("span"));
    probe.style.cssText = "position: absolute; white-space: pre; font-size: 100px";
    const width = (text: string) => {
      probe.textContent = text;
      return probe.getBoundingClientRect().width;
    };
    const space = (letter: string) => width(`${letter} n`) - width(letter) - width("n");
    return [..."abcdefghijklmnopqrstuvwxyz0123456789"].filter((one) => space(one) < space("n") - 1);
  });
  expect(narrow).toEqual([]);
});

test("where letters are four times as large, the order bar covers nothing", async ({ open, page }) => {
  await page.setViewportSize({ width: 320, height: 256 }); // what is left of 1280 by 1024
  await open();
  await order(page, 5);
  await page.locator(".rail").first().scrollIntoViewIfNeeded();
  const covered = await page.evaluate(() => {
    const board = document.querySelector(".rail")!.getBoundingClientRect();
    return document.elementFromPoint(160, board.top + 5)?.closest("#till") !== null;
  });
  expect(covered).toBe(false);
});

for (const [width, height] of [[1440, 900], [1000, 700], [390, 664], [320, 568]] as const) {
  test(`the buttons stay where they are from week to week in a window of ${width} by ${height}`, async ({
    open,
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await open();
    const places = (ids: string[]) =>
      page.evaluate(
        (ids) =>
          ids.map((id) => {
            const { left, top } = document.getElementById(id)!.getBoundingClientRect();
            return `${id}: ${Math.round(left)}, ${Math.round(top)}`;
          }),
        ids,
      );
    const buttons = ["less", "units", "more", "go", "again", "rush"];
    const first = await places(buttons);
    // Words of all lengths: weeks with something left, sold out, and with nothing to sell.
    for (const units of [12, 8, 100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 14, 14, 14]) {
      await order(page, units);
      await expect.poll(() => places(buttons), `after an order of ${units}`).toEqual(first);
    }
    const now = await places(["go"]);
    await page.locator("#rush").click();
    await expect(page.locator("#go")).toHaveText("Lift the fog");
    await expect.poll(() => places(["go"]), "after the last week").toEqual(now);
  });
}

for (const [width, height] of [[1440, 900], [1366, 657], [1280, 720], [960, 700]] as const) {
  test(`the first order needs no scrolling in a window of ${width} by ${height}`, async ({ open, page }) => {
    await page.setViewportSize({ width, height });
    await open();
    for (const id of ["#head", "#said", "#facts", "#go", "#again", "#rush"]) {
      await expect(page.locator(id)).toBeInViewport({ ratio: 1 });
    }
    const prices = page.getByText(/^A pack left over costs/).filter({ visible: true }).first();
    await expect(prices).toBeInViewport({ ratio: 1 });
    // Whoever then clicks on stays where they are: nothing lies over the page here.
    for (let week = 0; week < 3; week++) await order(page, 9);
    await page.waitForTimeout(300);
    expect(await page.evaluate(() => scrollY)).toBe(0);
  });
}

for (const [width, height] of [[1440, 900], [1024, 768], [390, 664]] as const) {
  test(`the shelf stays where it is when the fog lifts, at ${width} by ${height}`, async ({ open, page }) => {
    await page.setViewportSize({ width, height });
    await open();
    for (let week = 0; week < 24; week++) await order(page, 9);
    const boards = () =>
      page.locator(".rail").evaluateAll((all) => all.map((one) => (one as HTMLElement).offsetTop));
    const before = await boards();
    await liftFog(page);
    expect(await boards()).toEqual(before);
  });
}

for (const [name, viewport] of Object.entries({ "wide page": DESK, phone: PHONE })) {
  test(`an automatic check finds nothing that shuts people out on a ${name}`, async ({
    open,
    page,
  }) => {
    await page.setViewportSize(viewport);
    await open();
    const problems = async () => {
      const { violations } = await new AxeBuilder({ page }).analyze();
      return violations.map(({ id, nodes }) => `${id}: ${nodes.map(({ html }) => html).join(" | ")}`);
    };
    await page.locator("#table summary").click();
    expect(await problems()).toEqual([]);
    for (let week = 0; week < 4; week++) await order(page, 0);
    expect(await problems()).toEqual([]);
    await page.locator("#rush").click();
    await expect(page.locator("#go")).toHaveText("Lift the fog");
    await liftFog(page);
    expect(await problems()).toEqual([]);
  });
}

test("a small pack in a sentence stays beside its word, however wide the page is", async ({ open, page }) => {
  await open();
  /** The words that begin on another line than the pack before them. */
  const apart = () =>
    page.evaluate(() =>
      [...document.querySelectorAll(".unit")].flatMap((pack) => {
        const box = pack.getBoundingClientRect();
        if (box.height === 0) return []; // not shown now
        const words = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        words.currentNode = pack;
        const next = words.nextNode() as Text;
        const letter = document.createRange();
        const at = next.data.search(/\S/);
        letter.setStart(next, at);
        letter.setEnd(next, at + 1);
        const { top, bottom } = letter.getBoundingClientRect();
        return top > box.bottom || bottom < box.top ? [next.data] : [];
      }),
    );
  const atAllWidths = async () => {
    const found: string[] = [];
    for (let width = 320; width <= 480; width += 4) {
      await page.setViewportSize({ width, height: 700 });
      found.push(...(await apart()).map((words) => `${width}: ${words}`));
    }
    return found;
  };
  await order(page, 0);
  expect(await atAllWidths()).toEqual([]);
  await page.locator("#rush").click();
  await expect(page.locator("#go")).toHaveText("Lift the fog");
  await liftFog(page);
  expect(await atAllWidths()).toEqual([]);
});

test("with a visitor's own few colours, nothing is told by a lost fill", async ({
  open,
  page,
  browserName,
}) => {
  test.skip(browserName === "webkit", "Safari never takes a page's colours away");
  await page.emulateMedia({ forcedColors: "active" });
  await open();
  await order(page, 0);
  await page.locator("#rush").click();
  await expect(page.locator("#go")).toHaveText("Lift the fog");
  await liftFog(page);
  const fills = (selector: string) =>
    page.locator(selector).evaluateAll((all) =>
      all.map((one) => {
        const { backgroundColor, backgroundImage } = getComputedStyle(one);
        return `${backgroundColor} ${backgroundImage}`;
      }),
    );
  const [held] = await fills(".bar .held");
  const [lost] = await fills(".bar .lost");
  const [behind] = await fills("body");
  expect(new Set([held, lost, behind]).size).toBe(3);
  const [chosen, other] = await fills(".stops span");
  expect(chosen).not.toBe(other);
  // The line of the forecast, and the dash that explains it, stand out from what lies behind them.
  const lines = await page.locator(".half").evaluateAll((halves) =>
    halves.map((half) => ({
      behind: getComputedStyle(half).backgroundColor,
      between: getComputedStyle(half).backgroundImage,
      line: getComputedStyle(half.querySelector(".zero")!).fill,
      dash: getComputedStyle(half.querySelector(".line")!, "::before").backgroundColor,
      words: getComputedStyle(half).color,
    })),
  );
  expect(lines).toHaveLength(2);
  for (const { behind, between, line, dash, words } of lines) {
    expect([line, dash]).toEqual([words, words]);
    expect(words).not.toBe(behind);
    expect(between).toBe("none");
  }
});

test("whoever is in a hurry gets from the top to the one-minute part, and back to the game", async ({
  open,
  page,
}) => {
  await page.setViewportSize(PHONE);
  await open();
  await order(page, 5);
  const link = page.getByRole("link", { name: "What is this?" });
  await link.scrollIntoViewIfNeeded();
  await link.click();
  const minute = page.getByRole("heading", { name: "If you have one minute" });
  await expect(minute).toBeInViewport({ ratio: 1 });
  await expect(page.locator("#go")).not.toBeInViewport(); // the order bar doesn't lie above it
  await page.goBack();
  await expect(link).toBeInViewport();
  await expect(page.locator("#ask")).toContainText("Order for week 4");
});

for (const [name, viewport] of Object.entries({ "wide page": DESK, phone: PHONE })) {
  test(`the words above the shelf can be read on a ${name}, whatever lies behind them`, async ({
    open,
    page,
  }) => {
    await page.setViewportSize(viewport);
    await open();
    await page.evaluate(whole);
    /** Behind the lines of each text: its least contrast with the picture, and the most between two spots of it. */
    const contrasts = () =>
      page.evaluate(() => {
        const { pen, dots } = (window as unknown as Whole).whole();
        const at = document.querySelector("#scene")!.getBoundingClientRect();
        const light = (colour: Iterable<number>) =>
          [...colour]
            .slice(0, 3)
            .map((part) => part / 255)
            .map((part) => (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4))
            .reduce((all, part, i) => all + part * [0.2126, 0.7152, 0.0722][i]!, 0);
        const parts = [...document.querySelectorAll<HTMLElement>("#scene :is(.mark, .what, .banner, #head, .lead)")];
        return parts
          .filter((part) => part.offsetHeight > 0)
          .map((part) => {
            const ink = light(getComputedStyle(part).color.match(/[\d.]+/g)!.map(Number));
            const text = document.createRange();
            text.selectNodeContents(part);
            let [least, darkest, lightest] = [21, 1, 0];
            for (const line of [...text.getClientRects()].filter(({ width }) => width > 1)) {
              const area = [line.left - at.left, line.top - at.top, line.width, line.height];
              const { data } = pen.getImageData(...(area.map((n) => Math.round(n * dots)) as [number, number, number, number]));
              for (let i = 0; i < data.length; i += 4) {
                const spot = light(data.subarray(i, i + 3));
                const [dark, bright] = [ink, spot].sort((a, b) => a - b);
                least = Math.min(least, (bright! + 0.05) / (dark! + 0.05));
                [darkest, lightest] = [Math.min(darkest, spot), Math.max(lightest, spot)];
              }
            }
            const uneven = (lightest + 0.05) / (darkest + 0.05);
            return { words: part.textContent!.slice(0, 30), least, uneven };
          });
      });
    const readable = async (parts: number, most = Infinity) => {
      const found = await contrasts();
      expect(found).toHaveLength(parts);
      for (const { words, least, uneven } of found) {
        expect(least, words).toBeGreaterThanOrEqual(4.5);
        expect(uneven, `${words}: nothing was measured`).toBeGreaterThanOrEqual(1);
        expect(uneven, words).toBeLessThan(most);
      }
    };
    // While there is fog it keeps its lines away from the words, however the wind blows.
    await readable(5, 1.1);
    await page.waitForTimeout(1500);
    await readable(5, 1.1);
    for (let week = 0; week < 6; week++) await order(page, 0);
    await ended(page);
    await readable(5, 1.1);
    await page.locator("#rush").click();
    await expect(page.locator("#go")).toHaveText("Lift the fog");
    await liftFog(page);
    await readable(viewport === DESK ? 6 : 5); // on a phone the last sentence stands below the shelf
  });
}

test("nothing moves when a visitor asks for that", async ({ open, page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open();
  await page.locator("#rush").click();
  await expect(page.locator("#go")).toHaveText("Lift the fog");
  await liftFog(page);
  await page.getByRole("radio", { name: "€0.20" }).check();
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
});

for (const [name, viewport] of Object.entries({ "wide page": DESK, phone: PHONE })) {
  test(`nothing jumps while a ${name} opens, or when a week ends`, async ({ open, page, browserName }) => {
    test.skip(browserName === "webkit", "Safari doesn't tell a page what jumps");
    await page.setViewportSize(viewport);
    await page.addInitScript(() => {
      const jumps: string[] = [];
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries() as (PerformanceEntry & {
          value: number;
          sources: { node: Element | null }[];
        })[]) {
          const what = entry.sources.map(({ node }) => node?.id || node?.className || node?.nodeName);
          if (entry.value > 0.01) jumps.push(`${entry.value.toFixed(3)}: ${what.join(", ")}`);
        }
      }).observe({ type: "layout-shift", buffered: true });
      Object.assign(window, { jumps });
    });
    // As on a slow line: the browser has painted the page before the script comes.
    await page.route(/index-[^/]+\.js$/, async (route) => {
      await new Promise((done) => setTimeout(done, 400));
      await route.continue();
    });
    await open();
    await order(page, 12);
    await order(page, 0);
    await page.waitForTimeout(300);
    expect(await page.evaluate(() => (window as unknown as { jumps: string[] }).jumps)).toEqual([]);
  });
}

test("the start needs under 250 KB, all from here, and leaves no cookie", async ({ page }) => {
  const site = await serve();
  const files: { name: string; size: number }[] = [];
  const asked: string[] = [];
  page.on("request", (request) => asked.push(request.url()));
  page.on("response", async (answer) => {
    files.push({ name: answer.url(), size: (await answer.body()).length });
  });
  await page.goto(site.url);
  await expect(page.locator("#go")).toHaveText("Order 12");
  await page.waitForLoadState("networkidle");
  expect(files.every(({ name }) => name.startsWith(site.url))).toBe(true);
  const total = files.reduce((all, { size }) => all + size, 0);
  console.log(`first load: ${files.length} files, ${Math.round(total / 1000)} KB`);
  expect(total).toBeLessThan(250_000);
  // Once each, and by the worker.
  const at = ["worker-", "demand-", "study-"].map((name) => {
    expect(asked.filter((one) => one.includes(name)), name).toHaveLength(1);
    return asked.findIndex((one) => one.includes(name));
  });
  expect(at[0]).toBeLessThan(Math.min(at[1]!, at[2]!));

  await order(page, 5);
  const context = page.context();
  expect(await context.cookies()).toEqual([]);
  expect(await page.evaluate(() => ({ ...localStorage }))).toEqual({});
  expect(await page.evaluate(() => ({ ...sessionStorage }))).toEqual({
    "shelf-fog 4-124": '{"orders":[5],"lifted":false}',
  });
  site.close();
});

test("the first picture waits for no sales and for nothing that the planners know", async ({ page }) => {
  const site = await serve();
  const held: (() => void)[] = [];
  await page.route(/\/(shop|demand|study)-[^/]+\.json$/, async (route) => {
    await new Promise<void>((goOn) => held.push(goOn));
    await route.continue();
  });
  await page.goto(site.url);
  await expect.poll(() => held.length).toBe(3);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.locator("#said")).toHaveText("The shop is opening.");
  await page.evaluate(whole);
  const colours = await page.evaluate(() => {
    const { pen } = (window as unknown as Whole).whole();
    const { data } = pen.getImageData(0, 0, pen.canvas.width, pen.canvas.height);
    return new Set(new Uint32Array(data.buffer)).size;
  });
  expect(colours).toBeGreaterThan(3); // the shelf and the fog above it are drawn
  for (const goOn of held) goOn();
  await expect(page.locator("#go")).toHaveText("Order 12");
  site.close();
});

test("what people wanted is in the worker's files alone, and so is what the planners know", () => {
  const wanted = bundledDemand().wanted.map((row) => row.slice(0, 8).join(","));
  const known = Object.values(bundledStudy().planners).map(({ averages }) => averages.at(-1)!.toString());
  const past = bundledShop().history.sold.map((row) => row.slice(-13).join(","));
  const page = readFileSync(join(DIST, "index.html"), "utf8") + built("index.js") + built("worker.js");
  for (const part of [...wanted, ...known, ...past]) expect(page).not.toContain(part);
  for (const row of wanted) expect(built("demand.json")).toContain(row);
  for (const average of known) expect(built("study.json")).toContain(average);
  // The page doesn't even know the files' names. Only the worker does.
  for (const name of ["demand-", "study-"]) {
    expect(built("index.js")).not.toContain(name);
    expect(built("worker.js")).toContain(name);
  }
});
