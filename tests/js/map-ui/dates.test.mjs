import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const dates = await import(MAP + "dates.js");

test("isoDate formats a local Date as YYYY-MM-DD", () => {
  assert.equal(dates.isoDate(new Date(2025, 0, 5, 23, 59)), "2025-01-05");
});

test("dayOf takes the date part of a dive's start_local and rejects junk", () => {
  assert.equal(dates.dayOf("2025-06-14T10:03:00"), "2025-06-14");
  assert.equal(dates.dayOf("2025-06-14"), "2025-06-14");
  assert.equal(dates.dayOf("June 14"), null);
  assert.equal(dates.dayOf(null), null);
});

test("addDays crosses month and year boundaries", () => {
  assert.equal(dates.addDays("2024-12-31", 1), "2025-01-01");
  assert.equal(dates.addDays("2024-03-01", -1), "2024-02-29");
  assert.equal(dates.addDays("2025-03-30", 365), "2026-03-30");
});

test("daysBetween counts whole days, negative when b is earlier", () => {
  assert.equal(dates.daysBetween("2025-01-01", "2025-01-31"), 30);
  assert.equal(dates.daysBetween("2025-01-31", "2025-01-01"), -30);
});

test("clampDay keeps a day inside [min, max]", () => {
  assert.equal(dates.clampDay("2030-01-01", "2020-01-01", "2026-11-29"), "2026-11-29");
  assert.equal(dates.clampDay("2010-01-01", "2020-01-01", "2026-11-29"), "2020-01-01");
  assert.equal(dates.clampDay("2024-05-05", "2020-01-01", "2026-11-29"), "2024-05-05");
});

test("formatDay renders a short English label", () => {
  assert.equal(dates.formatDay("2025-06-14"), "Sat 14 Jun 2025");
  assert.equal(dates.formatDay(null), "—");
});

test("formatTime shows HH:MM from start_local", () => {
  assert.equal(dates.formatTime("2025-06-14T09:05:00"), "09:05");
  assert.equal(dates.formatTime("2025-06-14"), "");
});

test("groupByDay groups dives by start day, keeping input order", () => {
  const dives = [
    { id: 1, start_local: "2025-06-14T09:00:00" },
    { id: 2, start_local: "2025-06-14T13:00:00" },
    { id: 3, start_local: "2025-06-15T09:00:00" },
  ];
  assert.deepEqual(dates.groupByDay(dives).map((g) => [g.day, g.dives.map((d) => d.id)]), [
    ["2025-06-14", [1, 2]],
    ["2025-06-15", [3]],
  ]);
  assert.deepEqual(dates.groupByDay([]), []);
});

test("relativeAge says how long ago a timestamp was", () => {
  const now = Date.parse("2026-11-29T12:00:00Z");
  assert.equal(dates.relativeAge("2026-11-29T11:59:30Z", now), "just now");
  assert.equal(dates.relativeAge("2026-11-29T11:55:00Z", now), "5 min ago");
  assert.equal(dates.relativeAge("2026-11-29T09:00:00Z", now), "3 h ago");
  assert.equal(dates.relativeAge("garbage", now), "");
});
