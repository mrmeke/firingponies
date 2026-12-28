import assert from "node:assert/strict";
import { test } from "node:test";
import { link, readChoice, readDay, toQuery } from "./params.ts";

test("only real dates are accepted", () => {
  assert.equal(readDay({ day: "2026-06-28" }), "2026-06-28");
  assert.equal(readDay({ day: "2026-13-40" }), undefined);
  assert.equal(readDay({ day: "yesterday" }), undefined);
});

test("bad filter values are dropped, not passed on", () => {
  assert.deepEqual(JSON.parse(JSON.stringify(readChoice({ track_id: "1;drop", min_m: "abc", country: "KOR" }))), { country: "KOR" });
});

test("metres become yards, wide enough to keep the exact distance", () => {
  const q = toQuery({ min_m: "1200", max_m: "1200" });
  assert.ok(Number(q.min_yards) < 1312 && Number(q.max_yards) > 1312);
});

test("links keep the filters", () => assert.equal(link("2026-06-28", { country: "KOR", surface: undefined }), "/?day=2026-06-28&country=KOR"));
