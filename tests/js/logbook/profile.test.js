import { test } from "node:test";
import assert from "node:assert/strict";
import {
  niceStep, ticks, decimate, bands, buildProfile, nearestIndex, readout,
} from "../../../src/thermocline/static/js/logbook/profile.js";

// A small square-ish profile: down to 20 m, a deco stop, back up.
const S = (t_s, depth_m, temp_c = null, extra = {}) => ({
  t_s, depth_m, temp_c, pressure_bar: null, ppo2: null, cns: null,
  ndl_s: null, deco_stop_m: null, tts_s: null, ...extra,
});
const samples = [
  S(0, 0, 26), S(60, 10, 25), S(120, 20, 24, { ndl_s: 600 }), S(600, 20, 23, { ndl_s: 200 }),
  S(900, 18, 23, { ndl_s: 0, deco_stop_m: 3 }), S(1200, 3, null, { ndl_s: 0, deco_stop_m: 3 }),
  S(1500, 3, 25, { ndl_s: 900 }), S(1560, 0, 26),
];
const box = { width: 600, height: 300, margin: { top: 10, right: 40, bottom: 30, left: 50 } };

test("niceStep picks 1/2/5 x 10^n", () => {
  assert.equal(niceStep(100, 5), 20);
  assert.equal(niceStep(10, 5), 2);
  assert.equal(niceStep(7, 5), 1); // 1.4 rounds down, as d3.tickStep does
  assert.equal(niceStep(0.9, 4), 0.2);
  assert.equal(niceStep(0, 5), 1);
});

test("ticks cover the range on step multiples", () => {
  assert.deepEqual(ticks(0, 66, 4), [0, 20, 40, 60]);
  assert.deepEqual(ticks(23, 27, 4), [23, 24, 25, 26, 27]);
});

test("decimate keeps the deepest sample of each bucket and the endpoints", () => {
  const many = Array.from({ length: 1000 }, (_, i) => S(i, i === 501 ? 40 : 10));
  const d = decimate(many, 100);
  assert.ok(d.length <= 102);
  assert.equal(d[0].t_s, 0);
  assert.equal(d.at(-1).t_s, 999);
  assert.ok(d.some((s) => s.depth_m === 40));
  assert.equal(decimate(samples, 100), samples); // short input untouched
});

test("bands merge runs of deco and low-NDL samples", () => {
  assert.deepEqual(bands(samples), [
    { kind: "ndl", t0: 600, t1: 900 },
    { kind: "deco", t0: 900, t1: 1500 },
  ]);
  assert.deepEqual(bands([S(0, 0), S(10, 5)]), []);
});

test("buildProfile: inverted depth axis, metric", () => {
  const p = buildProfile(samples, { ...box, units: "metric" });
  const { x0, x1, y0, y1 } = p.plot;
  assert.deepEqual([x0, x1, y0, y1], [50, 560, 10, 270]);
  assert.equal(p.y(0), y0); // surface at the top
  assert.ok(p.y(20) > p.y(10)); // deeper is lower
  assert.equal(p.depthMax, 25); // nice ceiling above 20 m
  assert.equal(p.x(0), x0);
  assert.equal(p.x(1560), x1);
  assert.match(p.depthLine, /^M50(\.0+)?,10(\.0+)? L/);
  assert.ok(p.depthArea.endsWith("Z"));
  assert.deepEqual(p.yTicks.map((t) => t.label), ["0", "5", "10", "15", "20", "25"]);
  assert.equal(p.unit, "m");
  assert.ok(p.xTicks.every((t) => t.x >= x0 && t.x <= x1));
  assert.equal(p.xTicks[0].label, "0");
});

test("buildProfile: imperial converts the axis, not the samples", () => {
  const p = buildProfile(samples, { ...box, units: "imperial" });
  assert.equal(p.unit, "ft");
  assert.ok(p.depthMax >= 20 * 3.28);
  assert.equal(p.yTicks.at(-1).value, p.depthMax);
  assert.equal(samples[2].depth_m, 20);
});

test("buildProfile: temperature line breaks over gaps and has its own axis", () => {
  const p = buildProfile(samples, { ...box, units: "metric" });
  assert.ok(p.tempLine.startsWith("M"));
  assert.equal((p.tempLine.match(/M/g) || []).length, 2); // the null at t=1200 splits it
  assert.ok(p.tempTicks.length >= 2);
  assert.ok(p.tempY(26) < p.tempY(23)); // warmer is higher
});

test("buildProfile: no temperature, no line", () => {
  const p = buildProfile(samples.map((s) => ({ ...s, temp_c: null })), { ...box, units: "metric" });
  assert.equal(p.tempLine, null);
  assert.deepEqual(p.tempTicks, []);
});

test("buildProfile: band pixels and the deepest point", () => {
  const p = buildProfile(samples, { ...box, units: "metric" });
  assert.equal(p.bands.length, 2);
  assert.equal(p.bands[1].kind, "deco");
  assert.equal(p.bands[1].x0, p.x(900));
  assert.equal(p.deepest.t_s, 120);
});

test("buildProfile: empty input gives an empty chart", () => {
  const p = buildProfile([], { ...box, units: "metric" });
  assert.equal(p.empty, true);
  assert.equal(p.depthLine, "");
});

test("nearestIndex finds the closest sample by time", () => {
  assert.equal(nearestIndex(samples, -5), 0);
  assert.equal(nearestIndex(samples, 80), 1);
  assert.equal(nearestIndex(samples, 100), 2);
  assert.equal(nearestIndex(samples, 99999), samples.length - 1);
  assert.equal(nearestIndex([], 5), -1);
});

test("readout formats one sample in display units", () => {
  const r = readout(samples[3], "imperial");
  assert.equal(r.time, "10:00");
  assert.equal(r.depth, "65.6 ft");
  assert.equal(r.temp, "73 °F");
  assert.equal(r.ndl, "3 min");
  assert.equal(readout(samples[4], "metric").ndl, "deco 3.0 m");
  assert.equal(readout(samples[0], "metric").ndl, null);
});

test("a buddy's depths share the axes: a deeper one fits, and only my own time is drawn", () => {
  const other = [{ t_s: -120, depth_m: 5 }, { t_s: 60, depth_m: 12 }, { t_s: 600, depth_m: 31 }, { t_s: 5000, depth_m: 2 }];
  const alone = buildProfile(samples, box);
  const p = buildProfile(samples, { ...box, others: [other] });
  assert.ok(alone.depthMax < 31 && p.depthMax > 31);
  assert.equal(p.otherLines.length, 1);
  assert.equal(p.otherLines[0].split(" ").length, 2); // before my dive and after it: left out
  assert.equal(p.x(600), alone.x(600)); // my own time axis doesn't move
  assert.equal(p.deepest.depth_m, alone.deepest.depth_m);
  assert.deepEqual(alone.otherLines, []);
});
