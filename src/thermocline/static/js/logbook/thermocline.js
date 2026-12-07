// Temperature by depth, and the thermocline (ADR 0063): what a dive's samples say about the
// water column, and the geometry of the panel drawn beside the profile. Pure: no DOM, so it
// runs under node --test. Samples are SI, as GET /api/dives/<id>/samples returns them.
import { convert, unitLabel, fmt } from "../units.js";
import { ticks } from "./profile.js";

// The sensor starts at the air's temperature and takes a while to reach the water's: readings
// this soon after the first are left out of the curve. A minute, not longer: a descent to
// 30 m takes about three, and the top of the water is read then.
export const SETTLE_S = 60;
export const BIN_M = 1; // one point of the curve per metre of depth
export const MIN_BIN_SAMPLES = 2; // a metre the diver only passed through says too little
export const MIN_CURVE_BINS = 3; // fewer metres than this is no curve
// A thermocline: the water cools at least MIN_DROP_C within MAX_THICK_M, and the layer reaches
// up and down for as long as it keeps cooling EDGE_C_PER_M or faster.
export const MIN_DROP_C = 1.5;
export const MAX_THICK_M = 6;
export const EDGE_C_PER_M = 0.25;
// The panel's temperature scale is never narrower than this (display degrees), so one step of
// the sensor in even water does not look like an event.
const MIN_SPAN = { metric: 2, imperial: 4 };

const px = (v) => +v.toFixed(1);

// The curve: [{depth_m, temp_c, n}], shallowest first; depth_m is the middle of its metre,
// temp_c the mean of the n readings there, blended with the metres directly above and below
// in proportion to the time spent in each (readings come in whole degrees Fahrenheit).
// [] when the dive gives fewer than MIN_CURVE_BINS such metres.
export function tempByDepth(samples) {
  if (!samples.length) return [];
  const t0 = samples[0].t_s;
  const bins = new Map();
  for (const s of samples) {
    if (s.t_s - t0 < SETTLE_S || s.depth_m == null || s.temp_c == null) continue;
    const k = Math.floor(s.depth_m / BIN_M);
    const b = bins.get(k) ?? { k, sum: 0, n: 0 };
    b.sum += s.temp_c;
    b.n += 1;
    bins.set(k, b);
  }
  const kept = [...bins.values()].filter((b) => b.n >= MIN_BIN_SAMPLES).sort((a, b) => a.k - b.k);
  if (kept.length < MIN_CURVE_BINS) return [];
  return kept.map((b, i) => {
    const near = [kept[i - 1], b, kept[i + 1]].filter((o) => o && Math.abs(o.k - b.k) <= 1);
    const n = near.reduce((a, o) => a + o.n, 0);
    return { depth_m: (b.k + 0.5) * BIN_M, temp_c: near.reduce((a, o) => a + o.sum, 0) / n, n: b.n };
  });
}

// How fast the water cools between two points of the curve, °C per metre down.
const cooling = (a, b) => (a.temp_c - b.temp_c) / (b.depth_m - a.depth_m);

// The thermocline in a curve: {top_m, bottom_m, warm_c, cold_c}, or null. It starts from the
// thinnest stretch that cools MIN_DROP_C (of equally thin ones, the one that cools most).
export function findThermocline(curve) {
  let seed = null;
  for (let i = 0; i < curve.length; i++) {
    for (let j = i + 1; j < curve.length; j++) {
      const thick = curve[j].depth_m - curve[i].depth_m;
      if (thick > MAX_THICK_M) break;
      const drop = curve[i].temp_c - curve[j].temp_c;
      if (drop < MIN_DROP_C) continue;
      if (!seed || thick < seed.thick || (thick === seed.thick && drop > seed.drop)) {
        seed = { i, j, thick, drop };
      }
      break; // a longer stretch from the same top is never thinner
    }
  }
  if (!seed) return null;
  let { i, j } = seed;
  while (i > 0 && cooling(curve[i - 1], curve[i]) >= EDGE_C_PER_M) i--;
  while (j < curve.length - 1 && cooling(curve[j], curve[j + 1]) >= EDGE_C_PER_M) j++;
  return {
    top_m: curve[i].depth_m, bottom_m: curve[j].depth_m,
    warm_c: curve[i].temp_c, cold_c: curve[j].temp_c,
  };
}

// The curve's temperature at a depth: straight lines between its points, its end values
// beyond them; null with no curve.
export function tempAtDepth(curve, depth_m) {
  if (!curve.length) return null;
  if (depth_m <= curve[0].depth_m) return curve[0].temp_c;
  for (let i = 1; i < curve.length; i++) {
    const a = curve[i - 1], b = curve[i];
    if (depth_m <= b.depth_m) {
      return a.temp_c + ((depth_m - a.depth_m) / (b.depth_m - a.depth_m)) * (b.temp_c - a.temp_c);
    }
  }
  return curve.at(-1).temp_c;
}

// One sentence under the chart, in display units; "" with no curve.
export function describeWater(curve, thermo, units) {
  if (!curve.length) return "";
  if (thermo) {
    // a layer whose top is the curve's first metre starts at the surface: nothing is "above" it
    const surface = thermo.top_m <= BIN_M;
    return `Thermocline from ${surface ? "the surface" : fmt.depth(thermo.top_m, units)} to `
      + `${fmt.depth(thermo.bottom_m, units)}: ${fmt.temp(thermo.warm_c, units)} `
      + `${surface ? "at the top" : "above"}, ${fmt.temp(thermo.cold_c, units)} below.`;
  }
  const shown = curve.map((p) => convert.temp(p.temp_c, units));
  const within = Math.max(1, Math.ceil(Math.max(...shown) - Math.min(...shown) - 1e-9));
  return `No thermocline: the water stayed within ${within} ${unitLabel.temp(units)} from top to bottom.`;
}

// The panel beside the profile: temperature across (colder to the left), depth down on the
// profile's own scale `y` (buildProfile's, in metres), between x0 and x1.
// -> {line, ticks: [{x, value, label}], unit, band: {y0, y1} | null, tx(temp_c)}
export function buildDepthPanel(curve, thermo, { x0, x1, y, units = "metric" }) {
  const shown = curve.map((p) => convert.temp(p.temp_c, units));
  const min = Math.min(...shown), max = Math.max(...shown);
  const mid = (min + max) / 2;
  const half = Math.max(MIN_SPAN[units === "metric" ? "metric" : "imperial"] / 2, (max - min) / 2 + 0.5);
  const lo = Math.floor(mid - half), hi = Math.ceil(mid + half);
  const at = (d) => x0 + ((d - lo) / (hi - lo)) * (x1 - x0);
  const tx = (c) => at(convert.temp(c, units));
  return {
    line: curve.map((p, i) => `${i ? "L" : "M"}${px(tx(p.temp_c))},${px(y(p.depth_m))}`).join(" "),
    ticks: ticks(lo, hi, 2).map((v) => ({ x: px(at(v)), value: v, label: String(v) })),
    unit: unitLabel.temp(units),
    band: thermo ? { y0: y(thermo.top_m), y1: y(thermo.bottom_m) } : null,
    tx,
  };
}
