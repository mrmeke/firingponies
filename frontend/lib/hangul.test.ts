import assert from "node:assert/strict";
import { test } from "node:test";
import { roman } from "./hangul.ts";

test("Korean names get a reading and other names are left alone", () => {
  assert.equal(roman("서울"), "Seoul");
  assert.equal(roman("파티파워"), "Patipawo");
  assert.equal(roman("금아온포인트"), "Geumaonpointeu");
  assert.equal(roman("한 강"), "Han Gang");
  assert.equal(roman("LEDZEP"), null);
  assert.equal(roman(null), null);
});
