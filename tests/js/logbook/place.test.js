import { test } from "node:test";
import assert from "node:assert/strict";
import { placeOf, scrollFor } from "../../../src/thermocline/static/js/logbook/place.js";

// Visible logbook rows as logbook.js measures them: dives in the row, and its top and bottom
// relative to the viewport (negative = scrolled past).
const before = [
  { diveIds: [44], top: -130, bottom: -90 },
  { diveIds: [43], top: -90, bottom: -50 },
  { diveIds: [42], top: -50, bottom: -10 },
  { diveIds: [41], top: -10, bottom: 30 }, // the first row still in view
  { diveIds: [40], top: 30, bottom: 70 },
];

test("placeOf: the first row still in view, its offset and the scroll position", () => {
  assert.deepEqual(placeOf(before, 1200), { diveIds: [41], top: -10, y: 1200 });
});

test("placeOf: nothing in view keeps only the scroll position", () => {
  assert.deepEqual(placeOf([], 300), { diveIds: [], top: 0, y: 300 });
  assert.deepEqual(placeOf([{ diveIds: [1], top: -80, bottom: -40 }], 300), { diveIds: [], top: 0, y: 300 });
});

test("scrollFor: the same row goes back to the same offset", () => {
  const place = { diveIds: [41], top: -10, y: 1200 };
  // after the reload (scrolled to 0), rows above it were combined, so 41 sits higher up
  const after = [
    { diveIds: [44], top: 500 },
    { diveIds: [42, 43], top: 540 },
    { diveIds: [41], top: 580 },
  ];
  assert.equal(scrollFor(place, after, 0), 590);
});

test("scrollFor: a row absorbed into a combination is found by any of its dives", () => {
  const place = { diveIds: [41], top: 25, y: 900 };
  const after = [{ diveIds: [44], top: 100 }, { diveIds: [40, 41, 42], top: 800 }];
  assert.equal(scrollFor(place, after, 0), 775);
  // a combined row kept is found by its other parts too
  assert.equal(scrollFor({ diveIds: [40, 41], top: 0, y: 0 }, after, 0), 800);
});

test("scrollFor: a row that is gone falls back to the old scroll position", () => {
  assert.equal(scrollFor({ diveIds: [99], top: 0, y: 900 }, [{ diveIds: [1], top: 10 }], 0), 900);
  assert.equal(scrollFor({ diveIds: [], top: 0, y: 300 }, [], 0), 300);
});
