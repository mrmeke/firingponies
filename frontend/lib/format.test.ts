import assert from "node:assert/strict";
import { test } from "node:test";
import { clock, distance, num, odds, pct, postTime, shiftDay, signed, ticks, verdict } from "./format.ts";

test("distance uses each country's own units", () => {
  assert.equal(distance(1320, "USA"), "6f");
  assert.equal(distance(3850, "GBR"), "2m 1½f");
  assert.equal(distance(1760, "IRL"), "1m");
  assert.equal(distance(1312, "KOR"), "1,200 m");
  assert.equal(distance(null, "KOR"), "–");
});

test("missing numbers stay visibly missing", () => {
  assert.equal(pct(null), "–");
  assert.equal(odds(undefined), "–");
  assert.equal(signed(Number.NaN), "–");
});

test("axis ticks are round and cover the data", () => {
  assert.deepEqual(ticks(0, 0.27), [0, 0.1, 0.2, 0.3]);
  assert.deepEqual(ticks(1.72, 2.08), [1.7, 1.8, 1.9, 2, 2.1]);
  assert.deepEqual(ticks(3, 3), [3]);
  for (const [a, b] of [[80, 107], [-4599, 5800], [0.001, 0.0092]]) {
    const t = ticks(a, b);
    assert.ok(t[0] <= a && t.at(-1)! >= b && t.length <= 9, String(t));
  }
});

test("a tiny negative number is not shown as minus zero", () => assert.equal(num(-0.001, 2), "0.00"));

test("signs are explicit and zero has none", () => {
  assert.equal(signed(-0.111), "−11.1%");
  assert.equal(signed(0.02), "+2.0%");
  assert.equal(signed(-0.00001), "0.0%");
});

test("a race with an uncertain hour never shows one", () => {
  assert.equal(postTime("2025-05-14T12:00:00Z", null, true), "time not certain");
  assert.equal(postTime("2025-05-14T12:00:00Z", "Asia/Seoul", false), "21:00");
  assert.equal(postTime("2025-05-14T12:00:00Z", null, false), "12:00 UTC");
});

test("race times carry past the minute", () => {
  assert.equal(clock(72.5), "1:12.5");
  assert.equal(clock(119.97), "2:00.0");
});

test("days step across months", () => assert.equal(shiftDay("2026-03-01", -1), "2026-02-28"));

test("a comparison is only called better when the whole interval is", () => {
  assert.equal(verdict({ low: -0.2, high: -0.1 }), "better");
  assert.equal(verdict({ low: -0.2, high: 0.1 }), "no clear difference");
  assert.equal(verdict({ low: 0.1, high: 0.2 }), "worse");
  assert.equal(verdict({ low: null, high: null }), "too few races");
});
