// What one picture costs, painting included: node cost.mjs <dist> [name]
// 1. As in part one: a click on more/less, the script's own time and the time to the end of that frame.
// 2. While the fog drifts, a week passes and the fog lifts: the work of the page's own thread for each picture
//    (script, style, layout, paint and commit), and that of all threads and of the graphics process, from a trace.
import { chromium } from "@playwright/test";
import { serve } from "./open.mjs";
const [dist, name = dist] = process.argv.slice(2);
const site = await serve(dist);
const browser = await chromium.launch({ channel: process.env.CHANNEL || undefined });
const middle = (list) => list.toSorted((a, b) => a - b)[Math.floor(list.length / 2)] ?? NaN;
const say = (...all) => console.log(name, ...all);
const wait = (page, ms) => page.waitForTimeout(ms);

/** Milliseconds of work for each thread while `act` runs, and how many pictures of the fog were drawn. */
async function traced(page, cdp, act) {
  const events = [];
  const collect = ({ value }) => events.push(...value);
  cdp.on("Tracing.dataCollected", collect);
  await cdp.send("Tracing.start", { transferMode: "ReportEvents", traceConfig: { includedCategories: ["toplevel", "devtools.timeline", "__metadata"] } });
  const before = await page.evaluate(() => window.puts);
  await act();
  const puts = (await page.evaluate(() => window.puts)) - before;
  const done = new Promise((resolve) => cdp.once("Tracing.tracingComplete", resolve));
  await cdp.send("Tracing.end");
  await done;
  cdp.off("Tracing.dataCollected", collect);
  const names = new Map();
  for (const e of events) if (e.name === "thread_name") names.set(`${e.pid} ${e.tid}`, e.args.name);
  const sums = {};
  const tasks = events.filter((e) => e.ph === "X" && /RunTask|ThreadControllerImpl::RunTask|TaskGraphRunner::RunTask/.test(e.name));
  for (const e of tasks) {
    const thread = names.get(`${e.pid} ${e.tid}`) ?? "?";
    sums[thread] = (sums[thread] ?? 0) + e.dur / 1000;
  }
  const kinds = {};
  for (const [thread, ms] of Object.entries(sums)) {
    const kind = /CrRendererMain/.test(thread) ? "page" : /CrGpuMain|Gpu|Viz/i.test(thread) ? "graphics" : /Compositor|Raster|ThreadPool/i.test(thread) ? "compositor" : null;
    if (kind) kinds[kind] = (kinds[kind] ?? 0) + ms;
  }
  return { puts, kinds };
}

for (const [size, width, height, dpr] of [["1440", 1440, 900, 2], ["390", 390, 664, 3]]) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: dpr });
  const page = await context.newPage();
  await page.addInitScript(() => {
    window.puts = 0;
    const { putImageData } = CanvasRenderingContext2D.prototype;
    CanvasRenderingContext2D.prototype.putImageData = function (...all) { window.puts++; return putImageData.apply(this, all); };
  });
  await page.goto(site.url);
  await page.locator("#go").getByText(/Order/).waitFor();
  const cdp = await context.newCDPSession(page);
  await wait(page, 1000);
  for (const slow of [1, 4]) {
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: slow });
    const { script, frame } = await page.evaluate(async () => {
      const [more, less] = ["more", "less"].map((id) => document.getElementById(id));
      const [script, frame] = [[], []];
      for (let i = 0; i < 40; i++) {
        await new Promise((done) => requestAnimationFrame(done));
        const start = performance.now();
        (i % 2 ? less : more).click();
        script.push(performance.now() - start);
        await new Promise((done) => requestAnimationFrame(() => setTimeout(done)));
        frame.push(performance.now() - start);
      }
      return { script, frame };
    });
    say(`${size}, slowed ${slow}x, one click: script ${middle(script).toFixed(1)} ms, to the end of the frame ${middle(frame).toFixed(1)} ms`);
    // The same 40 clicks once more, with all that the threads do for them.
    const { kinds } = await traced(page, cdp, () => page.evaluate(async () => {
      const [more, less] = ["more", "less"].map((id) => document.getElementById(id));
      for (let i = 0; i < 40; i++) {
        await new Promise((done) => requestAnimationFrame(done));
        (i % 2 ? less : more).click();
        await new Promise((done) => requestAnimationFrame(() => setTimeout(done)));
      }
    }));
    say(`${size}, slowed ${slow}x, all work for one click and its picture: ${["page", "compositor", "graphics"].map((kind) => `${kind} ${((kinds[kind] ?? 0) / 40).toFixed(1)}`).join(", ")} ms`);
    if (!(await page.locator("#mist").count())) continue;
    const per = ({ puts, kinds }) => `${puts} pictures, for each: ${Object.entries(kinds).map(([kind, ms]) => `${kind} ${(ms / puts).toFixed(1)}`).join(", ")} ms`;
    say(`${size}, slowed ${slow}x, drifting 4 s: ${per(await traced(page, cdp, () => wait(page, 4000)))}`);
  }
  if (await page.locator("#mist").count()) {
    for (const slow of [1, 4]) {
      await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
      await page.evaluate(() => sessionStorage.clear());
      await page.reload();
      await page.locator("#go").getByText(/Order/).waitFor();
      await page.locator("#units").fill("8");
      await wait(page, 800);
      await cdp.send("Emulation.setCPUThrottlingRate", { rate: slow });
      const per = ({ puts, kinds }) => `${puts} pictures, for each: ${Object.entries(kinds).map(([kind, ms]) => `${kind} ${(ms / puts).toFixed(1)}`).join(", ")} ms`;
      say(`${size}, slowed ${slow}x, 26 weeks pass in 3.2 s: ${per(await traced(page, cdp, async () => { await page.evaluate(() => document.getElementById("rush").click()); await wait(page, 3600); }))}`);
      await wait(page, 700);
      say(`${size}, slowed ${slow}x, the fog lifts in 3.6 s: ${per(await traced(page, cdp, async () => { await page.evaluate(() => document.getElementById("go").click()); await wait(page, 3700); }))}`);
    }
  }
  await context.close();
}
await browser.close();
site.close();
