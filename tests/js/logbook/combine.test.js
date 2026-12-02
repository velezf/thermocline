import { test } from "node:test";
import assert from "node:assert/strict";
import {
  combineConfirm, combineRequest, diveIdsOf, rowCount, rowDiveIds,
} from "../../../src/thermocline/static/js/logbook/combine.js";

// Logbook rows as logbook.js reads them: a single dive, or a combination (data-parts).
const rows = [
  { id: "43", diveIds: [43] },
  { id: "41", diveIds: [41, 42] },
  { id: "40", diveIds: [40] },
];

test("rowDiveIds: a combined row's parts, else the row's own dive", () => {
  assert.deepEqual(rowDiveIds({ id: "41", parts: "41,42" }), [41, 42]);
  assert.deepEqual(rowDiveIds({ id: "43" }), [43]);
  assert.deepEqual(rowDiveIds({ id: "43", parts: "" }), [43]);
});

test("diveIdsOf: picked rows become every dive in them, in list order", () => {
  assert.deepEqual(diveIdsOf(rows, new Set([40, 41])), [41, 42, 40]);
  assert.deepEqual(diveIdsOf(rows, [43]), [43]);
  assert.deepEqual(diveIdsOf(rows, []), []);
});

test("combineRequest: two or more picked rows -> POST /api/combinations with all their dives", () => {
  assert.deepEqual(combineRequest(rows, [43, 40]), {
    method: "POST", url: "/api/combinations", body: { dive_ids: [43, 40] },
  });
});

test("combineRequest: one row is not enough, even a combined one", () => {
  assert.throws(() => combineRequest(rows, [43]), /two or more/);
  assert.throws(() => combineRequest(rows, [41]), /two or more/);
  assert.throws(() => combineRequest(rows, []), /two or more/);
});

test("rowCount: a combination counts once in a trip or course", () => {
  assert.equal(rowCount([41, 42, 43], rows), 2);
  assert.equal(rowCount([42], rows), 1);
  assert.equal(rowCount([], rows), 0);
  assert.equal(rowCount([99], rows), 0); // a dive not on the page
});

test("combineConfirm names the dives and promises nothing is merged", () => {
  const text = combineConfirm("No. 41 and No. 42");
  assert.match(text, /No\. 41 and No\. 42/);
  assert.match(text, /own record/);
  assert.match(text, /Split/);
});
