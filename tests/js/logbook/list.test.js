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

// --- batch edit on the logbook list ---
import { batchChanges, batchSiteHref, rangeSelect } from "../../../src/thermocline/static/js/logbook/list.js";

test("batchChanges: only filled fields, trimmed; weight from display units; tags normalized and added", () => {
  const got = batchChanges({ buddy: " Sam ", divemaster: "", suit: "5mm", tank: "", entry: "boat",
    weight: "10", tags: "Boat, wreck, boat" }, "imperial");
  assert.deepEqual(Object.keys(got).sort(), ["add_tags", "buddy", "entry", "suit", "weight_kg"]);
  assert.equal(got.buddy, "Sam");
  assert.equal(got.add_tags, "Boat, wreck");
  assert.ok(Math.abs(got.weight_kg - 4.5359) < 0.001);
  assert.equal(batchChanges({ weight: "4.5" }, "metric").weight_kg, 4.5);
  assert.deepEqual(batchChanges({ buddy: "  ", tags: " , " }, "metric"), {});
  assert.throws(() => batchChanges({ weight: "heavy" }, "metric"), /weight/i);
});

test("rangeSelect: shift-click selects everything between the anchor and the row, either way", () => {
  assert.deepEqual(rangeSelect([1, 2, 3, 4, 5], 2, 4), [2, 3, 4]);
  assert.deepEqual(rangeSelect([1, 2, 3, 4, 5], 4, 2), [2, 3, 4]);
  assert.deepEqual(rangeSelect([1, 2, 3], null, 3), [3]);
  assert.deepEqual(rangeSelect([1, 2, 3], 9, 2), [2]);
});

test("batchSiteHref opens the picker on exactly the selected dives", () => {
  assert.equal(batchSiteHref([37, 33]), "/inbox?dives=37,33");
});
