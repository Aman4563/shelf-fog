/** The sections below the shelf, once the fog has lifted. */
import { judged, type Judged } from "./account";
import { $, el } from "./dom";
import type { Ending, ShelfLog } from "./messages";
import { answer, bills, euro, everywhere, seasonal, verdict, won } from "./words";

export function showForecasts(log: ShelfLog, ending: Ending): void {
  const { reported, real, text } = verdict(log, ending);
  $("reported").textContent = reported;
  $("real").textContent = real;
  $("verdict").textContent = text;

  const forecasts = judged(log, ending);
  bars($<SVGSVGElement>("bysales"), forecasts, "sold");
  bars($<SVGSVGElement>("bydemand"), forecasts, "wanted");
  // The key names a sign only if it is there.
  $("hatched").hidden = $("bysales").querySelector("[fill='url(#mist)']") === null;
  $("orange").hidden = $("bydemand").querySelector("[fill='url(#missed)']") === null;
  $("forecasts").replaceChildren(
    ...forecasts.map(({ week, forecast, sold, wanted }) =>
      el(
        "tr",
        {},
        el("th", { scope: "row" }, `${week + 1} to ${week + 3}`),
        ...[forecast.toFixed(1), sold, wanted].map((cell) => el("td", {}, String(cell))),
      ),
    ),
  );
}

/** One bar for each forecast, from the forecast to what came. Both drawings have the same scale. */
function bars(svg: SVGSVGElement, forecasts: Judged[], by: "sold" | "wanted"): void {
  const off = (one: Judged, what: "sold" | "wanted") => one[what] - one.forecast;
  const all = forecasts.flatMap((one) => [off(one, "sold"), off(one, "wanted")]);
  const [high, low] = [Math.max(1, ...all), Math.min(-1, ...all)];
  const pitch = 100 / forecasts.length;
  const tall = (units: number) => (100 * units) / (high - low);
  const zero = tall(high);
  svg.replaceChildren();

  type Kind = "came" | "missed" | "mist";
  const draw = (k: number, from: number, to: number, kind: Kind, wider = 0) => {
    const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    const [top, bottom] = [zero - tall(Math.max(from, to)), zero - tall(Math.min(from, to))];
    const place = {
      x: `${(k + 0.16 - wider) * pitch}%`,
      width: `${(0.68 + 2 * wider) * pitch}%`,
      y: `${top}%`,
      height: `${Math.max(bottom - top, 0.6)}%`,
      ...(kind === "came" ? { class: kind } : { fill: `url(#${kind})` }),
    };
    for (const [name, value] of Object.entries(place)) rect.setAttribute(name, value);
    svg.append(rect);
  };
  if (by === "wanted") pattern(svg, "missed", 8, "rotate(45)", ["#ff7a2f", "#e05c14"], 4);
  else pattern(svg, "mist", 7, "", ["#ebefe8", "#c2cfc3"], 2.5);

  forecasts.forEach((one, k) => {
    const [sold, wanted] = [off(one, "sold"), off(one, "wanted")];
    if (by === "sold") {
      // Whatever the report can't see still lies in the fog.
      if (one.dark) draw(k, Math.max(sold, 0) + (high - low) * 0.03, high, "mist", 0.06);
      draw(k, 0, sold, "came");
    } else {
      draw(k, 0, wanted, wanted > Math.max(sold, 0) ? "missed" : "came");
      if (wanted > sold && sold > 0) draw(k, 0, sold, "came");
    }
  });
  const line = document.createElementNS("http://www.w3.org/2000/svg", "rect");
  for (const [name, value] of Object.entries({ x: "0", width: "100%", height: "2", class: "zero" })) {
    line.setAttribute(name, value);
  }
  line.setAttribute("y", `${zero}%`);
  svg.append(line);
}

function pattern(svg: SVGSVGElement, id: string, side: number, turned: string, colours: [string, string], thick: number): void {
  const make = (tag: string, parts: Record<string, string | number>) => {
    const made = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(parts)) made.setAttribute(name, String(value));
    return made;
  };
  const tile = make("pattern", { id, width: side, height: side, patternUnits: "userSpaceOnUse", patternTransform: turned });
  tile.append(
    make("rect", { width: side, height: side, fill: colours[0] }),
    make("rect", { width: side, height: thick, fill: colours[1] }),
  );
  svg.append(tile);
}

/** Who, what they do, and what they paid. */
const line = (name: string, about: string, cost: string, ...more: Node[]) =>
  el(
    "li",
    {},
    el("span", { class: "who" }, name, about ? el("small", {}, about) : null),
    el("b", {}, cost),
    ...more,
  );

/** All amounts are tenths of a euro. */
export function showPrices(ending: Ending, prices: readonly number[], holdCost: number): void {
  // One scale for all prices, so that a bar that gets shorter stands for less money.
  const most = Math.max(
    1,
    ...prices.flatMap((price) => bills(ending, price, holdCost).map(({ left, missed }) => left + missed)),
  );
  const show = (price: number) => {
    $("answer").textContent = answer(ending, price, holdCost);
    const rows = bills(ending, price, holdCost);
    if ($("bars").children.length === 0) {
      $("bars").append(
        ...rows.map(({ name, about, cost }) =>
          line(
            name,
            about,
            cost,
            el("span", { class: "bar" }, el("i", { class: "held" }), el("i", { class: "lost" })),
            el("span", { class: "unseen" }),
          ),
        ),
      );
    }
    rows.forEach(({ cost, left, missed, parts }, i) => {
      const row = $("bars").children[i]!;
      row.querySelector("b")!.textContent = cost;
      row.querySelector<HTMLElement>(".held")!.style.width = `${(100 * left) / most}%`;
      row.querySelector<HTMLElement>(".lost")!.style.width = `${(100 * missed) / most}%`;
      row.querySelector(".unseen")!.textContent = parts;
    });
    $("won").textContent = won(ending, price, holdCost);

    const all = everywhere(ending, price, holdCost);
    $("all").textContent = all.title;
    $("luck").textContent = all.text;
    $("sums").replaceChildren(...all.rows.map(({ name, about, cost }) => line(name, about, cost)));
    $("season").textContent = seasonal(ending, price, holdCost);
  };
  $("stops").replaceChildren(
    ...prices.map((price, i) => {
      const stop = el("input", { type: "radio", name: "price", value: price, checked: i === 0 });
      stop.addEventListener("change", () => show(price));
      return el("label", {}, stop, el("span", {}, euro(price)));
    }),
  );
  show(prices[0]!);
}
