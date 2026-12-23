// Does the pinned forecasting model run correctly, and fast enough, in a browser?
// Usage: node check.mjs   Exit 0: keep, 1: drop, 2: the check could not decide.
import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { cpus, loadavg } from "node:os";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { compare, verdict } from "./compare.mjs";

const HERE = fileURLToPath(new URL(".", import.meta.url));
const ROOT = join(HERE, "..", "..");
const MODEL = join(ROOT, ".cache", "browser-model");
const ORT = join(HERE, "node_modules", "onnxruntime-web", "dist");
const SLOWDOWN = 4;
const FORECASTS = 6;
const SHAPE = [1, 9, 64];
const PAGES = {
  "/": join(HERE, "index.html"),
  "/page.mjs": join(HERE, "page.mjs"),
  "/compare.mjs": join(HERE, "compare.mjs"),
  "/model/model.onnx": join(MODEL, "model.onnx"),
  "/ort/ort.wasm.min.mjs": join(ORT, "ort.wasm.min.mjs"),
  "/ort/ort-wasm-simd-threaded.mjs": join(ORT, "ort-wasm-simd-threaded.mjs"),
  "/ort/ort-wasm-simd-threaded.wasm": join(ORT, "ort-wasm-simd-threaded.wasm"),
};
const TYPES = { ".html": "text/html", ".mjs": "text/javascript", ".wasm": "application/wasm" };

async function pinned() {
  const lock = JSON.parse(await readFile(join(ROOT, "data.lock"), "utf8"));
  const bodies = {};
  for (const pin of lock["browser-model"].files) {
    const body = await readFile(join(MODEL, pin.path));
    const hash = createHash("sha256").update(body).digest("hex");
    if (body.length !== pin.size || hash !== pin.sha256) throw new Error(`${pin.path} has changed`);
    bodies[pin.path] = body;
  }
  return JSON.parse(bodies["reference-cases.json"].toString("utf8"));
}

async function serve() {
  const server = createServer(async (request, response) => {
    const file = PAGES[request.url];
    if (!file) return response.writeHead(404).end();
    const type = TYPES[extname(file)] ?? "application/octet-stream";
    response.writeHead(200, { "content-type": type }).end(await readFile(file));
  });
  await new Promise((ready) => server.listen(0, "127.0.0.1", ready));
  return { server, origin: `http://127.0.0.1:${server.address().port}` };
}

/** Open the page, load the model and run the inputs, with the processor slowed `rate` times. */
async function visit(browser, origin, rate, inputs) {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const refused = [];
  await context.route("**/*", (route) => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    refused.push(route.request().url());
    return route.abort();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(300_000);
  const devtools = await context.newCDPSession(page);
  await devtools.send("Emulation.setCPUThrottlingRate", { rate });
  await page.goto(origin);
  await page.waitForFunction(() => window.check);
  const loadBefore = loadavg()[0];
  const version = await page.evaluate(() => window.check.version);
  const loopBefore = await page.evaluate(() => window.check.loop());
  const load = await page.evaluate(() => window.check.load());
  const forecasts = [];
  for (const input of inputs) {
    forecasts.push(await page.evaluate((values) => window.check.forecast(values), input));
  }
  const loopAfter = await page.evaluate(() => window.check.loop());
  await context.close();
  const machineLoad = [loadBefore, loadavg()[0]];
  return { version, loops: [loopBefore, loopAfter], load, forecasts, refused, machineLoad };
}

const mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;

async function main() {
  const references = await pinned();
  const { server, origin } = await serve();
  const browser = await chromium.launch({ channel: "chromium" });
  try {
    const full = await visit(browser, origin, 1, references.map((one) => one.input));
    const cases = references.map((one, i) => {
      const { shape, data } = full.forecasts[i];
      const result = compare(one.forecast, data);
      const matches = result.matches && String(shape) === String(SHAPE);
      return { name: one.name, ...result, matches };
    });
    // The same input each time: the graph has a fixed size, so the input doesn't change the work.
    const slow = await visit(browser, origin, SLOWDOWN, Array(FORECASTS).fill(references[0].input));
    const slowMs = slow.forecasts.map((one) => one.ms);
    const result = {
      at: new Date().toISOString(),
      browser: browser.version(),
      processor: `${cpus()[0].model}, ${cpus().length} cores`,
      runtime: full.version,
      ...verdict(cases, slowMs, mean(slow.loops) / mean(full.loops)),
      cases,
      fullSpeed: { ...full.load, forecastsMs: full.forecasts.map((one) => one.ms) },
      slowed: { ...slow.load, forecastsMs: slowMs },
      loopsMs: { fullSpeed: full.loops, slowed: slow.loops },
      machineLoad: { fullSpeed: full.machineLoad, slowed: slow.machineLoad },
      refusedRequests: [...full.refused, ...slow.refused],
    };
    const text = JSON.stringify(result, null, 2);
    const folder = join(ROOT, ".cache", "model-check");
    await mkdir(folder, { recursive: true });
    await writeFile(join(folder, `${result.at.replaceAll(":", "-")}.json`), text);
    console.log(text);
    console.log(result.keep === null ? "undecided" : result.keep ? "keep" : "drop");
    return result.keep === null ? 2 : result.keep ? 0 : 1;
  } finally {
    await browser.close();
    server.close();
  }
}

try {
  process.exitCode = await main();
} catch (error) {
  console.error(error);
  process.exitCode = 2;
}
