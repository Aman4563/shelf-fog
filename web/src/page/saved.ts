/**
 * The orders of this tab, so that a phone that threw the page away brings the visitor back to their
 * week. They stay in the tab: nothing is sent, and closing it forgets them.
 */
const NAME = "shelf-fog";

export function savedOrders(product: string | null): number[] {
  try {
    const saved = JSON.parse(sessionStorage.getItem(NAME) ?? "null") as unknown;
    if (!saved || typeof saved !== "object" || !("orders" in saved) || !("product" in saved)) return [];
    const { orders } = saved;
    const fine = (units: unknown) => Number.isInteger(units) && Number(units) >= 0 && Number(units) <= 999;
    const right = saved.product === product && Array.isArray(orders) && orders.length <= 26;
    return right && orders.every(fine) ? orders : [];
  } catch {
    return []; // storage can be switched off
  }
}

export function saveOrders(product: string | null, orders: number[]): void {
  try {
    sessionStorage.setItem(NAME, JSON.stringify({ product, orders }));
  } catch {
    // Then a page that was thrown away starts from the beginning.
  }
}
