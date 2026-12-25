/** The choice of another shelf at the end: all twelve, with what they sold before the game. */
import { $, el } from "./dom";
import type { Shelf } from "./messages";
import { load } from "./saved";
import { average } from "./words";

/** The size of a small shelf in its own units. The style sheet makes it as wide as it fits. */
const [WIDTH, HEIGHT] = [130, 60];

export function showShelves(shelves: readonly Shelf[], mine: string): void {
  $("shelves").replaceChildren(
    ...shelves.map((shelf) => {
      const [store, name] = shelf.product.split("-");
      const here = shelf.product === mine;
      const run = here || load(shelf.product).lifted;
      return el(
        "li",
        {},
        el(
          "a",
          here ? { "aria-current": "true" } : { href: `?product=${shelf.product}` },
          small(shelf),
          el("b", {}, `${average(shelf)} a\u00a0week`),
          el(
            "small",
            {},
            `product ${name} in store ${store}`,
            ...(run ? [", ", el("span", { class: "beside" }, "you have run it")] : []),
          ),
        ),
      );
    }),
  );
}

/** What it sold each week, one pack for each unit. As on the large shelf, a fast one has more side by side. */
function small({ before }: Shelf): SVGSVGElement {
  const most = Math.max(...before);
  const across = Math.ceil(most / 25);
  const tall = Math.min(4.5, HEIGHT / Math.ceil(most / across));
  const pitch = WIDTH / before.length;
  const wide = (0.82 * pitch) / across;
  const packs = before.flatMap((sold, week) =>
    Array.from({ length: sold }, (_, i) => {
      const x = (week + 0.09) * pitch + (i % across) * wide;
      const y = HEIGHT - (Math.floor(i / across) + 1) * tall;
      return `M${x.toFixed(2)} ${(y + 0.2 * tall).toFixed(2)}h${(wide * 0.92).toFixed(2)}v${(0.8 * tall).toFixed(2)}h${(-wide * 0.92).toFixed(2)}z`;
    }),
  );
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", packs.join(""));
  svg.setAttribute("viewBox", `0 0 ${WIDTH} ${HEIGHT}`);
  svg.setAttribute("aria-hidden", "true");
  svg.append(path);
  return svg;
}
