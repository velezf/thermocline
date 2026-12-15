// Dive profile geometry: samples (SI, as GET /api/dives/<id>/samples returns them) ->
// SVG path strings, ticks and scales. Pure: no DOM, so it runs under node --test.
// The depth axis is inverted (surface at the top); temperature has its own right axis.
import { convert, unitLabel, fmt } from "../units.js";

export const LOW_NDL_S = 300; // shade the last five minutes of no-deco time
const TEMP_GAP_S = 300; // longer gaps between temperature readings break the line

const clean = (v) => +v.toFixed(9);
const px = (v) => +v.toFixed(1);
const label = (v) => String(+v.toFixed(6));

// A "nice" step (1, 2 or 5 x 10^n) splitting `range` into about `target` intervals.
export function niceStep(range, target = 5) {
  if (!(range > 0)) return 1;
  const raw = range / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const f = raw / mag;
  const nice = f >= Math.sqrt(50) ? 10 : f >= Math.sqrt(10) ? 5 : f >= Math.SQRT2 ? 2 : 1;
  return clean(nice * mag);
}

export function ticks(min, max, target = 5, step = niceStep(max - min, target)) {
  const out = [];
  for (let v = Math.ceil(min / step - 1e-9) * step; v <= max + 1e-9; v += step) out.push(clean(v));
  return out;
}

// Keep at most ~maxPoints samples: the endpoints plus the deepest of each bucket, so
// the maximum depth always survives.
export function decimate(samples, maxPoints = 1200) {
  if (samples.length <= maxPoints) return samples;
  const out = [samples[0]];
  const size = (samples.length - 2) / (maxPoints - 2);
  for (let b = 0; b < maxPoints - 2; b++) {
    const lo = 1 + Math.floor(b * size);
    const hi = Math.min(samples.length - 1, 1 + Math.floor((b + 1) * size));
    let best = null;
    for (let i = lo; i < hi; i++) {
      if (best === null || (samples[i].depth_m ?? -1) > (best.depth_m ?? -1)) best = samples[i];
    }
    if (best) out.push(best);
  }
  out.push(samples.at(-1));
  return out;
}

function bandKind(s) {
  if (s.deco_stop_m > 0 || s.ndl_s === 0) return "deco";
  if (s.ndl_s != null && s.ndl_s < LOW_NDL_S) return "ndl";
  return null;
}

// Runs of deco / low-NDL samples as time ranges: [{kind, t0, t1}].
export function bands(samples) {
  const out = [];
  let open = null;
  for (const s of samples) {
    const kind = bandKind(s);
    if (open && open.kind !== kind) { open.t1 = s.t_s; out.push(open); open = null; }
    if (kind && !open) open = { kind, t0: s.t_s, t1: s.t_s };
  }
  if (open) { open.t1 = samples.at(-1).t_s; if (open.t1 > open.t0) out.push(open); }
  return out;
}

// Temperature readings as [{s, brk}], thinned to about maxPoints. brk starts a new
// segment: the first reading, or one after more than TEMP_GAP_S of samples that carried
// no temperature (sparse readings with nothing between them still join up).
function tempPoints(samples, maxPoints) {
  const all = [];
  let prev = -1;
  samples.forEach((s, i) => {
    if (s.temp_c == null) return;
    const brk = prev < 0 || (i - prev > 1 && s.t_s - samples[prev].t_s > TEMP_GAP_S);
    all.push({ s, brk });
    prev = i;
  });
  if (all.length <= maxPoints) return all;
  const k = Math.ceil(all.length / maxPoints);
  return all.filter((p, j) => p.brk || j % k === 0 || j === all.length - 1 || all[j + 1]?.brk);
}

const TIME_STEPS_MIN = [1, 2, 5, 10, 15, 20, 30, 60, 120];

// others: depth lines to draw along (buddies on the same dive, ADR 0066), as samples on this
// dive's clock. They share the axes: the depth axis reaches the deepest of all, the time axis
// stays this dive's, and what falls outside it is left out.
// maxTimeTicks: the most steps the time axis may have (a narrow plot asks for fewer).
export function buildProfile(samples, { width, height, margin, units = "metric", maxPoints, maxTimeTicks = 8, others = [] } = {}) {
  const plot = { x0: margin.left, x1: width - margin.right, y0: margin.top, y1: height - margin.bottom };
  const unit = unitLabel.depth(units);
  const withDepth = samples.filter((s) => s.depth_m != null);
  const base = {
    width, height, plot, unit, tempUnit: unitLabel.temp(units),
    depthLine: "", depthArea: "", tempLine: null, bands: [],
    xTicks: [], yTicks: [], tempTicks: [], deepest: null, otherLines: [],
  };
  if (withDepth.length === 0) {
    return { ...base, empty: true, depthMax: 0, x: () => plot.x0, y: () => plot.y0, tempY: () => null };
  }

  const t0 = samples[0].t_s;
  const tMax = Math.max(samples.at(-1).t_s, t0 + 1);
  const x = (t) => plot.x0 + ((t - t0) / (tMax - t0)) * (plot.x1 - plot.x0);

  // depth axis in display units, with one step of headroom below the deepest point
  const deepest = withDepth.reduce((a, s) => (s.depth_m > a.depth_m ? s : a));
  const along = others.map((o) => o.filter((s) => s.depth_m != null && s.t_s >= t0 && s.t_s <= tMax));
  const deepestOfAll = along.flat().reduce((d, s) => Math.max(d, s.depth_m), deepest.depth_m);
  const deepDisp = convert.depth(deepestOfAll, units);
  const dStep = niceStep(deepDisp || 1, 5);
  const depthMax = clean((Math.floor(deepDisp / dStep + 1e-9) + 1) * dStep);
  const y = (m) => plot.y0 + (convert.depth(m, units) / depthMax) * (plot.y1 - plot.y0);

  const most = maxPoints ?? Math.max(200, Math.round((plot.x1 - plot.x0) * 2));
  const path = (list) => list.map((s, i) => `${i ? "L" : "M"}${px(x(s.t_s))},${px(y(s.depth_m))}`).join(" ");
  const pts = decimate(withDepth, most);
  const line = path(pts);
  const area = `${line} L${px(x(pts.at(-1).t_s))},${px(plot.y0)} L${px(x(pts[0].t_s))},${px(plot.y0)} Z`;

  // time axis in whole minutes
  const minutes = (tMax - t0) / 60;
  const tStep = TIME_STEPS_MIN.find((m) => minutes / m <= maxTimeTicks) ?? 240;
  const xTicks = ticks(0, minutes, 0, tStep).map((m) => ({ x: px(x(t0 + m * 60)), value: m, label: label(m) }));
  const yTicks = ticks(0, depthMax, 0, dStep).map((v) => ({
    y: px(plot.y0 + (v / depthMax) * (plot.y1 - plot.y0)), value: v, label: label(v),
  }));

  // temperature: own scale, warmer is higher
  const temps = tempPoints(samples, pts.length);
  let tempLine = null, tempTicks = [], tempY = () => null;
  if (temps.length) {
    const disp = temps.map(({ s }) => convert.temp(s.temp_c, units));
    const lo = Math.floor(Math.min(...disp)) - 1, hi = Math.ceil(Math.max(...disp)) + 1;
    const ty = (d) => plot.y1 - ((d - lo) / (hi - lo)) * (plot.y1 - plot.y0);
    tempY = (c) => ty(convert.temp(c, units));
    tempLine = temps.map(({ s, brk }) => `${brk ? "M" : "L"}${px(x(s.t_s))},${px(tempY(s.temp_c))}`).join(" ");
    tempTicks = ticks(lo, hi, 4).map((v) => ({ y: px(ty(v)), value: v, label: label(v) }));
  }

  return {
    ...base, empty: false, depthMax, x, y, tempY,
    depthLine: line, depthArea: area, tempLine, tempTicks, xTicks, yTicks,
    otherLines: along.map((o) => path(decimate(o, most))),
    bands: bands(samples).map((b) => ({ ...b, x0: x(b.t0), x1: x(b.t1) })),
    deepest: { ...deepest, x: x(deepest.t_s), y: y(deepest.depth_m) },
  };
}

// Index of the sample nearest in time to t (binary search; samples sorted by t_s).
export function nearestIndex(samples, t) {
  if (!samples.length) return -1;
  let lo = 0, hi = samples.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (samples[mid].t_s <= t) lo = mid; else hi = mid;
  }
  return Math.abs(samples[hi].t_s - t) < Math.abs(samples[lo].t_s - t) ? hi : lo;
}

// One sample as display strings for the hover readout.
export function readout(s, units) {
  let ndl = null;
  if (s.deco_stop_m > 0) ndl = `deco ${fmt.depth(s.deco_stop_m, units, 1)}`;
  else if (s.ndl_s != null) ndl = `${Math.floor(s.ndl_s / 60)} min`;
  return {
    time: fmt.duration(s.t_s),
    depth: fmt.depth(s.depth_m, units, 1),
    temp: s.temp_c == null ? null : fmt.temp(s.temp_c, units),
    ndl,
    pressure: s.pressure_bar == null ? null : fmt.pressure(s.pressure_bar, units),
    ppo2: s.ppo2 == null ? null : s.ppo2.toFixed(2),
  };
}
