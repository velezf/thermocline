import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const O = await import(MAP + "outlook.js").catch(() => ({}));

// The dive outlook strip in the site panel (ADR 0050). The API sends SI values and unit-free
// notes; these pure functions write each line in the viewer's units (units.js).

const factors = {
  wind: { level: 2, speed_ms: 8.23, from_deg: 70, from_compass: "ENE", exposure: "onshore", time: "2026-12-02T14:00:00Z" },
  waves: { level: 3, height_m: 1.2, period_s: 6.4, from_deg: 70, from_compass: "ENE", exposure: "onshore", time: "2026-12-02T15:00:00Z" },
  current: { level: 1, speed_ms: 0.41, toward_deg: 270, time: "2026-12-02T13:00:00Z" },
};
const day = {
  date: "2026-12-02", level: 3, label: "Expect to self-rescue", confidence: "confident",
  window: { start: "2026-12-02T13:00:00Z", end: "2026-12-02T22:00:00Z" },
  reasons: [
    { factor: "waves", level: 3, notes: ["rolling in here"] },
    { factor: "wind", level: 2, notes: ["onshore here"] },
    { factor: "current", level: 1, notes: [] },
  ],
  factors,
};

test("each level has its own chip class", () => {
  assert.equal(O.levelClass(1), "outlook-l1");
  assert.equal(O.levelClass(4), "outlook-l4");
});

test("a day's short name comes from its date, whatever the browser's zone", () => {
  assert.equal(O.dayName("2026-12-02"), "Wed 2");
  assert.equal(O.dayName("2026-12-07"), "Mon 7");
  assert.equal(O.dayLong("2026-12-02"), "Wed 2 Dec");
});

test("reason lines are written in the viewer's units", () => {
  const [waves, wind, current] = day.reasons;
  assert.equal(O.reasonLine(wind, factors, "imperial"), "Wind ENE 16 kn, onshore here");
  assert.equal(O.reasonLine(wind, factors, "metric"), "Wind ENE 8.2 m/s, onshore here");
  assert.equal(O.reasonLine(waves, factors, "imperial"), "Waves 4 ft at 6 s from ENE, rolling in here");
  assert.equal(O.reasonLine(waves, factors, "metric"), "Waves 1.2 m at 6 s from ENE, rolling in here");
  assert.equal(O.reasonLine(current, factors, "metric"), "Current 0.8 kn");
});

test("a reason whose factor is missing writes nothing", () => {
  assert.equal(O.reasonLine({ factor: "current", level: 1, notes: [] }, { wind: factors.wind }, "metric"), "");
});

test("a chip carries its level, label and reasons; later days are faded", () => {
  const chip = O.chipModel(day, "imperial");
  assert.equal(chip.cls, "outlook-l3");
  assert.equal(chip.text, "Wed 2");
  assert.equal(chip.faded, false);
  assert.equal(chip.label, "Expect to self-rescue");
  assert.deepEqual(chip.lines, ["Waves 4 ft at 6 s from ENE, rolling in here", "Wind ENE 16 kn, onshore here", "Current 0.8 kn"]);
  assert.equal(chip.title, "Wed 2 Dec: Expect to self-rescue\nWaves 4 ft at 6 s from ENE, rolling in here\nWind ENE 16 kn, onshore here\nCurrent 0.8 kn");
  const later = O.chipModel({ ...day, confidence: "less certain" }, "imperial");
  assert.equal(later.faded, true);
  assert.match(later.title, /^Wed 2 Dec: Expect to self-rescue \(less certain\)\n/);
});

test("the strip model: exposure text, one chip per day, and what is missing", () => {
  const data = {
    site_id: 3, generated_at: "2026-12-02T15:00:00Z",
    exposure: { text: "Faces west.", inland: false },
    days: [day, { ...day, date: "2026-12-03", level: 1, label: "Sunday afternoons and wide boulevards" }],
    sources: { current: { dataset: "cmems", reason: "no Copernicus Marine login" } },
    missing: ["current"],
    yardstick: { wave_height_m: null, current_speed_ms: null },
  };
  const m = O.outlookModel(data, "metric");
  assert.equal(m.exposure, "Faces west.");
  assert.equal(m.chips.length, 2);
  assert.equal(m.chips[1].cls, "outlook-l1");
  assert.deepEqual(m.missing, ["No current: no Copernicus Marine login"]);
  assert.equal(m.empty, null);
});

test("an inland site shows its exposure text and no chips; no days otherwise says so", () => {
  const inland = O.outlookModel({ exposure: { text: "Inland water: no sea forecast applies.", inland: true }, days: [], sources: {}, missing: [] }, "metric");
  assert.equal(inland.exposure, "Inland water: no sea forecast applies.");
  assert.deepEqual(inland.chips, []);
  assert.equal(inland.empty, null);
  const none = O.outlookModel({ exposure: null, days: [], sources: { exposure: { reason: "tiles down" } }, missing: ["exposure"] }, "metric");
  assert.equal(none.exposure, null);
  assert.equal(none.empty, "No forecast days to show.");
  assert.deepEqual(none.missing, ["No exposure: tiles down"]);
});

test("an error answer becomes a quiet note", () => {
  assert.equal(O.errorNote({ ok: false, status: 503, error: "network disabled" }), "Outlook offline (network disabled).");
  assert.equal(O.errorNote({ ok: false, status: 502, error: "x" }), "Outlook unavailable.");
});
