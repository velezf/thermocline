// Temperature by depth and the thermocline (ADR 0063): what a dive's samples say about the
// water column, and the geometry of the panel drawn beside the profile.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  SETTLE_S, MIN_DROP_C, MAX_THICK_M, tempByDepth, findThermocline, tempAtDepth, describeWater,
  buildDepthPanel,
} from "../../../src/thermocline/static/js/logbook/thermocline.js";
import { buildProfile } from "../../../src/thermocline/static/js/logbook/profile.js";

const S = (t_s, depth_m, temp_c = null) => ({
  t_s, depth_m, temp_c, pressure_bar: null, ppo2: null, cns: null,
  ndl_s: null, deco_stop_m: null, tts_s: null,
});

// A dive read every 10 s: down to `max` in `down` minutes, `bottom` minutes there, up in `up`
// minutes. `water(depth)` is the sea's temperature; `air` (if given) is what the sensor reads
// for the first minute, before it has taken the water's temperature.
function dive({ max, water, down = 3, bottom = 10, up = 20, air = null }) {
  const out = [];
  const end = (down + bottom + up) * 60;
  for (let t = 0; t <= end; t += 10) {
    const m = t / 60;
    const depth = m <= down ? (max * m) / down
      : m <= down + bottom ? max
      : max * (1 - (m - down - bottom) / up);
    out.push(S(t, Math.max(0, depth), air != null && t < 60 ? air : water(depth)));
  }
  return out;
}
const curve = (pairs) => pairs.map(([depth_m, temp_c]) => ({ depth_m, temp_c, n: 6 }));
// 27.2 °C above about 17 m, 21 °C below about 22 m: the front page's example.
const layered = (d) => 21 + 6.2 / (1 + Math.exp((d - 19.5) / 1.15));

test("tempByDepth: one point per metre of depth, shallowest first", () => {
  const c = tempByDepth(dive({ max: 18, water: () => 26 }));
  assert.ok(c.length >= 15);
  assert.equal(c[0].depth_m, 0.5); // the middle of the first metre
  assert.deepEqual(c.map((p) => p.depth_m), [...c.map((p) => p.depth_m)].sort((a, b) => a - b));
  assert.ok(c.every((p) => Math.abs(p.temp_c - 26) < 1e-9 && p.n >= 2));
});

test("tempByDepth leaves out the first minute, when the sensor still reads the air", () => {
  assert.equal(SETTLE_S, 60);
  const c = tempByDepth(dive({ max: 18, water: () => 26, air: 35 }));
  assert.ok(c.length >= 15);
  assert.ok(c.every((p) => p.temp_c < 26.001), "the air's 35 °C reached the curve");
});

test("tempByDepth keeps what was read from the second minute on", () => {
  // the dive's first two minutes are at 3.5 m, a depth it never comes back to
  const rows = [];
  for (let t = 0; t < 60; t += 10) rows.push(S(t, 3.5, 30)); // still the air's
  for (let t = 60; t < 120; t += 10) rows.push(S(t, 3.5, 24)); // the water's
  for (let t = 120; t < 240; t += 10) rows.push(S(t, 9.5, 20));
  for (let t = 240; t < 360; t += 10) rows.push(S(t, 13.5, 20));
  const c = tempByDepth(rows);
  assert.deepEqual(c.map((p) => p.depth_m), [3.5, 9.5, 13.5]);
  assert.equal(c[0].temp_c, 24); // the second minute's six readings, none of the first's
  assert.equal(c[0].n, 6);
});

test("tempByDepth: the mean of what was read in each metre", () => {
  const rows = [S(0, 0, 30)];
  for (let t = 200; t < 260; t += 10) rows.push(S(t, 5.2, 25)); // six readings of 25
  for (let t = 260; t < 280; t += 10) rows.push(S(t, 5.8, 27)); // two of 27, same metre
  for (let t = 280; t < 400; t += 10) rows.push(S(t, 9.5, 20));
  for (let t = 400; t < 520; t += 10) rows.push(S(t, 13.5, 20));
  const c = tempByDepth(rows);
  assert.deepEqual(c.map((p) => p.depth_m), [5.5, 9.5, 13.5]);
  assert.equal(c[0].temp_c, 25.5); // (6 x 25 + 2 x 27) / 8; no neighbouring metre to blend with
  assert.equal(c[0].n, 8);
});

test("tempByDepth blends each metre with the metres beside it, by time spent there", () => {
  const rows = [S(0, 0, 30)];
  for (let t = 200; t < 240; t += 10) rows.push(S(t, 4.5, 26)); // 4 readings
  for (let t = 240; t < 320; t += 10) rows.push(S(t, 5.5, 24)); // 8 readings
  for (let t = 320; t < 360; t += 10) rows.push(S(t, 6.5, 22)); // 4 readings
  const c = tempByDepth(rows);
  assert.deepEqual(c.map((p) => p.depth_m), [4.5, 5.5, 6.5]);
  assert.equal(c[1].temp_c, 24); // (4 x 26 + 8 x 24 + 4 x 22) / 16
  assert.ok(Math.abs(c[0].temp_c - (4 * 26 + 8 * 24) / 12) < 1e-9);
});

test("tempByDepth wants two readings in a metre, and three metres for a curve", () => {
  // a fast descent crosses each metre once: only where the diver stayed counts
  const quick = [S(0, 0, 26)];
  for (let i = 0; i < 12; i++) quick.push(S(130 + i * 10, 2 + i * 1.5, 26));
  for (let t = 260; t < 400; t += 10) quick.push(S(t, 19.5, 26));
  assert.deepEqual(tempByDepth(quick), []); // one metre with enough readings is no curve
  assert.deepEqual(tempByDepth(dive({ max: 1.8, water: () => 26 })), []); // a pool: two metres
  assert.deepEqual(tempByDepth([]), []);
  // readings with no temperature or no depth are left out
  const blind = dive({ max: 18, water: () => 26 }).map((s) => ({ ...s, temp_c: null }));
  assert.deepEqual(tempByDepth(blind), []);
  const nowhere = dive({ max: 18, water: () => 26 }).map((s) => ({ ...s, depth_m: null }));
  assert.deepEqual(tempByDepth(nowhere), []);
});

test("findThermocline: a sharp layer, with the water above and below it", () => {
  const found = findThermocline(tempByDepth(dive({ max: 30, water: layered })));
  assert.ok(found, "no thermocline found in layered water");
  assert.ok(found.top_m >= 14 && found.top_m <= 18.5, `top ${found.top_m}`);
  assert.ok(found.bottom_m >= 20.5 && found.bottom_m <= 25, `bottom ${found.bottom_m}`);
  assert.ok(found.warm_c > 26 && found.cold_c < 22.5, `${found.warm_c} -> ${found.cold_c}`);
});

test("findThermocline: water that cools gently all the way down has none", () => {
  assert.equal(MIN_DROP_C, 1.5);
  assert.equal(MAX_THICK_M, 6);
  // 6 °C in 30 m is a lot of cooling, but never 1.5 °C within 6 m
  assert.equal(findThermocline(tempByDepth(dive({ max: 30, water: (d) => 27 - 0.2 * d }))), null);
  assert.equal(findThermocline(tempByDepth(dive({ max: 22, water: () => 26.7 }))), null);
  assert.equal(findThermocline([]), null);
});

test("findThermocline: one step of the sensor (1 °F) is not a thermocline", () => {
  const stepped = (d) => (d < 10 ? 26.67 : 26.11);
  assert.equal(findThermocline(tempByDepth(dive({ max: 20, water: stepped }))), null);
});

test("findThermocline: warmer water underneath is not a thermocline", () => {
  assert.equal(findThermocline(curve([[0.5, 20], [1.5, 20], [2.5, 22], [3.5, 24], [4.5, 24]])), null);
});

test("findThermocline: the layer reaches as far as the water keeps cooling fast", () => {
  // an invented lake: even water on top, cooling ever faster down to 8.5 m, steady below.
  // The thinnest 1.5 °C is between 7.5 and 8.5 m; the layer runs up to where cooling slows.
  const lake = curve([[0.5, 18.0], [1.5, 17.8], [2.5, 17.7], [3.5, 17.0], [4.5, 16.0],
    [5.5, 14.9], [6.5, 13.6], [7.5, 12.0], [8.5, 9.9], [9.5, 9.8], [10.5, 9.8]]);
  assert.deepEqual(findThermocline(lake), { top_m: 2.5, bottom_m: 8.5, warm_c: 17.7, cold_c: 9.9 });
  // water that cools from its first metre: the layer starts at the top of the curve
  const fromTheTop = curve([[0.5, 18.0], [1.5, 17.0], [2.5, 15.8], [3.5, 14.0], [4.5, 13.9]]);
  assert.deepEqual(findThermocline(fromTheTop), { top_m: 0.5, bottom_m: 3.5, warm_c: 18.0, cold_c: 14.0 });
});

test("tempAtDepth reads the curve between its points and holds its ends", () => {
  const c = curve([[4.5, 26], [5.5, 24], [9.5, 20]]);
  assert.equal(tempAtDepth(c, 5), 25);
  assert.equal(tempAtDepth(c, 7.5), 22);
  assert.equal(tempAtDepth(c, 0), 26); // shallower than the curve
  assert.equal(tempAtDepth(c, 30), 20); // deeper
  assert.equal(tempAtDepth([], 5), null);
});

test("describeWater says where the thermocline was, in the diver's units", () => {
  const c = curve([[0.5, 27.1], [17.4, 27.1], [21.6, 21.2], [29.5, 21.0]]);
  const thermo = { top_m: 17.4, bottom_m: 21.6, warm_c: 27.1, cold_c: 21.2 };
  assert.equal(describeWater(c, thermo, "metric"),
    "Thermocline from 17 m to 22 m: 27 °C above, 21 °C below.");
  assert.equal(describeWater(c, thermo, "imperial"),
    "Thermocline from 57 ft to 71 ft: 81 °F above, 70 °F below.");
  // a layer that begins in the first metre has no water above it
  const fromTheTop = { top_m: 0.5, bottom_m: 3.5, warm_c: 18.0, cold_c: 14.0 };
  assert.equal(describeWater(c, fromTheTop, "imperial"),
    "Thermocline from the surface to 11 ft: 64 °F at the top, 57 °F below.");
});

test("describeWater says so when there was none", () => {
  const even = curve([[0.5, 26.7], [10.5, 26.7], [21.5, 26.4]]); // 0.3 °C, 0.54 °F
  assert.equal(describeWater(even, null, "imperial"),
    "No thermocline: the water stayed within 1 °F from top to bottom.");
  assert.equal(describeWater(even, null, "metric"),
    "No thermocline: the water stayed within 1 °C from top to bottom.");
  const gentle = curve([[0.5, 27], [15.5, 25.5], [29.5, 24.2]]); // 2.8 °C: never "within 2"
  assert.equal(describeWater(gentle, null, "metric"),
    "No thermocline: the water stayed within 3 °C from top to bottom.");
  assert.equal(describeWater([], null, "metric"), "");
});

test("buildDepthPanel: colder to the left, on the profile's own depth scale", () => {
  const samples = dive({ max: 30, water: layered });
  const p = buildProfile(samples, { width: 800, height: 300, margin: { top: 24, right: 260, bottom: 26, left: 46 } });
  const c = tempByDepth(samples), thermo = findThermocline(c);
  const panel = buildDepthPanel(c, thermo, { x0: 600, x1: 780, y: p.y, units: "metric" });
  assert.ok(panel.tx(27) > panel.tx(21));
  assert.ok(panel.tx(21) >= 600 && panel.tx(27.2) <= 780);
  assert.equal(panel.unit, "°C");
  assert.match(panel.line, /^M[\d.]+,[\d.]+( L[\d.]+,[\d.]+)+$/);
  assert.equal(panel.line.split(" ").length, c.length);
  assert.deepEqual(panel.band, { y0: p.y(thermo.top_m), y1: p.y(thermo.bottom_m) });
  assert.ok(panel.ticks.length >= 2);
  for (const t of panel.ticks) {
    assert.ok(t.x >= 600 && t.x <= 780, `tick at ${t.x}`);
    assert.match(t.label, /^-?\d+$/);
  }
  // the curve is drawn where the profile puts those depths
  const [x, y] = panel.line.split(" ")[0].slice(1).split(",").map(Number);
  assert.ok(Math.abs(y - p.y(c[0].depth_m)) < 0.06);
  assert.ok(Math.abs(x - panel.tx(c[0].temp_c)) < 0.06);
});

test("buildDepthPanel: even water does not fill the panel with one degree", () => {
  const c = curve([[0.5, 26.7], [10.5, 26.7], [21.5, 26.5]]);
  const y = (m) => 24 + m * 10;
  const metric = buildDepthPanel(c, null, { x0: 0, x1: 100, y, units: "metric" });
  assert.equal(metric.band, null);
  assert.ok(metric.tx(27.7) - metric.tx(26.7) <= 50, "one °C is at most half the panel");
  const imperial = buildDepthPanel(c, null, { x0: 0, x1: 100, y, units: "imperial" });
  assert.equal(imperial.unit, "°F");
  assert.ok(imperial.tx(26.7 + 1 / 1.8) - imperial.tx(26.7) <= 25, "one °F is at most a quarter");
});

test("buildProfile: a narrow plot can ask for fewer time ticks", () => {
  const samples = dive({ max: 18, water: () => 26, down: 3, bottom: 27, up: 20 }); // 50 minutes
  const box = { width: 600, height: 300, margin: { top: 10, right: 40, bottom: 30, left: 50 } };
  const usual = buildProfile(samples, box);
  const narrow = buildProfile(samples, { ...box, maxTimeTicks: 3 });
  assert.deepEqual(usual.xTicks.map((t) => t.value), [0, 10, 20, 30, 40, 50]);
  assert.deepEqual(narrow.xTicks.map((t) => t.value), [0, 20, 40]);
});
