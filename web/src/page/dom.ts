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

/** A text with its small packs. */
export const drawn = (text: readonly Piece[]): (Node | string)[] =>
  text.map((piece) =>
    typeof piece === "string" ? piece : el("i", { class: `unit ${piece.pack}` }),
  );
