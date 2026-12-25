/** Two short names for what a page does all the time. Text never becomes markup here. */
import type { Piece } from "./words";

export function $<T extends Element = HTMLElement>(id: string): T {
  return document.getElementById(id) as unknown as T;
}

type Child = Node | string | null;
type Parts = Record<string, string | number | boolean>;

/** An element with attributes and children: `el("td", { class: "guess" }, "at least 7")`. */
export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  parts: Parts = {},
  ...children: Child[]
): HTMLElementTagNameMap[K] {
  const made = document.createElement(tag);
  for (const [name, value] of Object.entries(parts)) {
    if (value !== false) made.setAttribute(name, value === true ? "" : String(value));
  }
  made.append(...children.filter((child) => child !== null));
  return made;
}

/** A text with its small packs. No line ends between a pack and the word after it. */
export const drawn = (text: readonly Piece[]): (Node | string)[] =>
  text.flatMap((piece, i) => {
    if (typeof piece !== "string") return []; // it comes with its word
    const pack = text[i - 1];
    if (pack === undefined || typeof pack === "string") return [piece];
    const word = piece.split(" ", 1)[0]!;
    return [
      el("span", { class: "beside" }, el("i", { class: `unit ${pack.pack}` }), word),
      piece.slice(word.length),
    ];
  });
