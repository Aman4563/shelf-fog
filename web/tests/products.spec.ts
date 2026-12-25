/** Which product the page opens with, and what the other eleven order. Past sales alone decide. */
import { expect, test } from "@playwright/test";

import { openingRow, pastAverage, soldBefore } from "../src/page/products";
import { bundledShop } from "./data";

const shop = bundledShop();
const at = (row: string) => shop.rows.indexOf(row);

test("the page opens with the middle one of the three that sold fastest before the game", () => {
  const means = shop.rows.map((row, i) => {
    const last = shop.history.sold[i]!.slice(-13);
    return { row, mean: last.reduce((a, b) => a + b, 0) / 13 };
  });
  const [fastest, middle, third] = means.sort((a, b) => b.mean - a.mean);
  expect([fastest!.row, middle!.row, third!.row]).toEqual(["60-23", "4-124", "61-39"]);
  expect(shop.rows[openingRow(shop)]).toBe("4-124");
  expect(middle!.mean).toBeCloseTo(12.46, 2);
});

test("the rule looks at past sales and nothing else", () => {
  const sold = [...shop.history.sold];
  [sold[at("4-124")], sold[at("61-39")]] = [sold[at("61-39")]!, sold[at("4-124")]!];
  const swapped = { ...shop, history: { ...shop.history, sold } };
  expect(swapped.rows[openingRow(swapped)]).toBe("61-39");

  const other = structuredClone(shop);
  other.opening.shelf.reverse();
  other.opening.transit.reverse();
  other.settings.targets = {};
  expect(openingRow(other)).toBe(openingRow(shop));
});

test("every one of the 13 weeks before the game has a record", () => {
  for (const row of shop.history.notObserved) expect(row.slice(-13)).not.toContain(true);
});

test("the past average is what the study's opening stock was made from", () => {
  shop.rows.forEach((_, i) => {
    expect(soldBefore(shop, i)).toHaveLength(13);
    const average = pastAverage(shop, i);
    expect([average, average]).toEqual(shop.opening.transit[i]);
  });
});
