import * as ort from "/ort/ort.wasm.min.mjs";
import { toInput } from "/compare.mjs";

// One thread, on the page's own thread: a plain static page can't share memory between threads, and
// the browser's processor slowdown may not reach a worker.
ort.env.wasm.numThreads = 1;
ort.env.wasm.proxy = false;
ort.env.wasm.wasmPaths = "/ort/";

let session;

async function timed(work) {
  const start = performance.now();
  const value = await work();
  return { ms: performance.now() - start, value };
}

window.check = {
  version: ort.env.versions.web,

  /** A fixed amount of plain arithmetic, to see how much the browser is slowed. */
  async loop() {
    const { ms } = await timed(async () => {
      let x = 1;
      for (let i = 0; i < 60_000_000; i += 1) x = (x * 48271) % 2147483647;
      window.loopResult = x;
    });
    return ms;
  },

  async load() {
    const download = await timed(async () => (await fetch("/model/model.onnx")).arrayBuffer());
    const start = await timed(() =>
      ort.InferenceSession.create(download.value, { executionProviders: ["wasm"] }),
    );
    session = start.value;
    return { downloadMs: download.ms, startMs: start.ms };
  },

  async forecast(values) {
    const input = toInput(values);
    const { ms, value } = await timed(async () => {
      const context = new ort.Tensor("float32", input, [1, input.length]);
      const { quantile_preds: output } = await session.run({ context });
      return { shape: [...output.dims], data: [...output.data] };
    });
    return { ms, ...value };
  },
};
