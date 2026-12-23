# Browser model check

Can a small forecasting model run on a visitor's own device, inside the page? This check decides
whether such a model is kept.

It runs one pinned model with ONNX Runtime Web, on one processor thread, in Chromium, and keeps the
model only if both of these hold:

1. **It gives the right answers.** Every value in the exporter's reference file is matched within 1%.
   Values near zero may differ by up to 0.0001, because 1% of almost nothing is smaller than rounding
   noise.
2. **It is fast enough.** With the processor slowed 4 times, every one of six forecasts in a row takes
   under 3 seconds, the slowest included. The check also times a plain loop, and a timing doesn't count
   if that loop was not at least 3 times slower. Loading the model is timed on its own.

A slowed laptop is not a phone, so a pass here is not proof for a real phone.

## Run it

From the root of the repository:

```sh
uv run shelffog fetch browser-model
cd web/model-check
npm ci
npx playwright install chromium
npm run check
```

The figures are printed, and saved in `.cache/model-check/`. The exit code is 0 for keep, 1 for drop
and 2 when the check could not decide. The page loads everything from your computer, and requests to
any other address are refused.

The model is named in the [data terms](../../docs/DATA_TERMS.md#browser-model).
