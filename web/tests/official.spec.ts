/** The organiser's own figures, from the organiser's own files. All costs are tenths of a euro. */
import { expect, test } from "@playwright/test";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createShop } from "../src/engine/shop";
import { ROOT } from "./data";

/** A fetched file, refused if it isn't the one that data.lock names. */
function fetched(name: string): string {
  const lock = JSON.parse(readFileSync(join(ROOT, "data.lock"), "utf8"));
  const pin = lock.vn2.files.find((file: { path: string }) => file.path.endsWith(name));
  const body = readFileSync(join(ROOT, ".cache", "vn2", name));
  expect(createHash("sha256").update(body).digest("hex"), name).toBe(pin.sha256);
  return body.toString("utf8");
}

/** The named columns, one line per row of the shop. */
function columns(text: string, names: string[]): number[][] {
  const [header, ...lines] = text.trim().split(/\r?\n/).map((line) => line.split(","));
  const at = names.map((name) => header!.indexOf(name));
  expect(at).not.toContain(-1);
  return lines.map((cells) => at.map((column) => Number(cells[column])));
}

test("the organiser's orders cost what the organiser says", () => {
  const weeks = Array.from({ length: 8 }, (_, week) =>
    new Date(Date.UTC(2024, 3, 15 + 7 * week)).toISOString().slice(0, 10),
  );
  // Only the official game's weeks are read. The year before them is kept for the final test (docs/final-test.md).
  const wanted = columns(fetched("Week 8 - 2024-06-03 - Sales.csv"), weeks);
  const state = columns(fetched("Week 0 - 2024-04-08 - Initial State.csv"), [
    "End Inventory",
    "In Transit W+1",
    "In Transit W+2",
  ]);
  // The game has no order in its last two weeks.
  const orders = weeks.slice(0, 6).map((day, week) => {
    const name = `Week ${week + 1} - ${day} - Order.csv`;
    const path = join(ROOT, "tests", "fixtures", "official", name);
    return columns(readFileSync(path, "utf8"), ["Orders"]).map((line) => line[0]!);
  });

  const shop = createShop({
    wanted,
    stock: {
      shelf: state.map((line) => line[0]!),
      transit: state.map((line) => [line[1]!, line[2]!]),
    },
    holdCost: 2,
    lostSaleCost: 10,
  });
  for (let week = 0; week < 8; week++) shop.step(orders[week] ?? wanted.map(() => 0));

  const weekly = weeks.map((_, week) =>
    shop.ledger().cost.reduce((total, row) => total + row[week]!, 0),
  );
  expect(wanted).toHaveLength(599);
  expect(weekly).toEqual([3806, 5332, 7848, 9154, 7332, 6032, 6040, 6934]);
  expect(weekly[0]! + weekly[1]!).toBe(9138); // 913.8 euros of setup
  expect(weekly.slice(2).reduce((a, b) => a + b)).toBe(43340); // a score of 4,334.0 euros
});
