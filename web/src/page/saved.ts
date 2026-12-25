/**
 * The orders of this tab, so that a phone that threw the page away brings the visitor back to their
 * week. Each shelf keeps its own. They stay in the tab: nothing is sent, and closing it forgets them.
 */
import { weeksPlayed } from "../../bundle/shop.json";

export interface Saved {
  orders: number[];
  /** The fog was lifted, so the page opens with the end. */
  lifted: boolean;
}

const name = (product: string) => `shelf-fog ${product}`;
const fine = (units: unknown) => Number.isInteger(units) && Number(units) >= 0 && Number(units) <= 999;

export function load(product: string): Saved {
  const nothing = { orders: [], lifted: false };
  try {
    const { orders, lifted } = JSON.parse(sessionStorage.getItem(name(product)) ?? "{}") as Partial<Saved>;
    if (!Array.isArray(orders) || orders.length > weeksPlayed || !orders.every(fine)) return nothing;
    return { orders, lifted: lifted === true && orders.length === weeksPlayed };
  } catch {
    return nothing; // storage can be switched off
  }
}

export function save(product: string, saved: Saved): void {
  try {
    sessionStorage.setItem(name(product), JSON.stringify(saved));
  } catch {
    // Then a page that was thrown away starts from the beginning.
  }
}
