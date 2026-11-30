import { test } from "node:test";
import assert from "node:assert/strict";
import { matches, totals } from "../../../src/thermocline/static/js/logbook/list.js";

test("matches: every word must appear, case-insensitive", () => {
  assert.equal(matches("Blue Heron Bridge | Sam | macro, night", ""), true);
  assert.equal(matches("Blue Heron Bridge | Sam | macro, night", "heron sam"), true);
  assert.equal(matches("Blue Heron Bridge | Sam | macro, night", "heron wreck"), false);
});

test("totals over the visible rows", () => {
  const rows = [
    { id: 1, duration_s: 3000, max_depth_m: 18 },
    { id: 2, duration_s: 2400, max_depth_m: 31.2 },
    { id: 3, duration_s: null, max_depth_m: null },
  ];
  assert.deepEqual(totals(rows), { dives: 3, bottom_s: 5400, deepest: rows[1] });
  assert.deepEqual(totals([]), { dives: 0, bottom_s: 0, deepest: null });
});

test("hm shows hours and minutes", async () => {
  const { hm } = await import("../../../src/thermocline/static/js/logbook/list.js");
  assert.equal(hm(7500), "2:05");
  assert.equal(hm(59), "0:00");
  assert.equal(hm(0), "0:00");
  assert.equal(hm(360000), "100:00");
});
