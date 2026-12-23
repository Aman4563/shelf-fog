import assert from "node:assert/strict";
import { test } from "node:test";
import { FLOOR, compare, toInput, verdict } from "./compare.mjs";

test("a value may differ by 1% and no more", () => {
  assert.equal(compare([[100, 200]], [100.9, 198.1]).matches, true);
  assert.equal(compare([[100, 200]], [100, 197.9]).matches, false);
  assert.equal(compare([[-100]], [-101.1]).matches, false);
});

test("near zero, the floor decides", () => {
  assert.equal(compare([[0]], [FLOOR * 0.9]).matches, true);
  assert.equal(compare([[0]], [FLOOR * 1.1]).matches, false);
});

test("the result names the largest differences and how many values needed the floor", () => {
  const result = compare([[100, 1e-8]], [100.5, 2e-8]);
  assert.equal(result.largestDifference, 0.5);
  assert.equal(result.largestRelative, 1);
  assert.equal(result.usedFloor, 1);
});

test("a wrong size or a missing number never matches", () => {
  assert.equal(compare([[1, 2]], [1]).matches, false);
  assert.equal(compare([[1]], [Number.NaN]).matches, false);
  assert.equal(compare([], []).matches, false);
});

test("a missing week stays missing", () => {
  const input = toInput([1, null, 0]);
  assert.ok(input instanceof Float32Array);
  assert.deepEqual([...input], [1, Number.NaN, 0]);
});

const cases = [{ matches: true }, { matches: true }];

test("keep needs every case and every forecast in time", () => {
  assert.equal(verdict(cases, [2000, 2999], 4).keep, true);
  assert.equal(verdict(cases, [2000, 3000], 4).keep, false);
  assert.equal(verdict([...cases, { matches: false }], [10], 4).keep, false);
  assert.equal(verdict([], [10], 4).keep, false);
  assert.equal(verdict(cases, [], 4).keep, false);
});

test("a timing counts only if the processor was really slowed", () => {
  assert.equal(verdict(cases, [10], 1.1).keep, null);
  assert.equal(verdict(cases, [10], Number.NaN).keep, null);
});
