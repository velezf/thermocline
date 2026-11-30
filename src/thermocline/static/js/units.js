// Display-unit conversion. Storage is SI (schema.sql); this is the only place that converts.
// Usage: import { fmt } from "/static/js/units.js"; fmt.depth(12.3, "imperial") -> "40 ft"
const M_TO_FT = 3.280839895;
const BAR_TO_PSI = 14.5037738;
const MS_TO_KN = 1.943844492;

export const convert = {
  depth: (m, u) => (m == null ? null : u === "metric" ? m : m * M_TO_FT),
  temp: (c, u) => (c == null ? null : u === "metric" ? c : c * 9 / 5 + 32),
  pressure: (bar, u) => (bar == null ? null : u === "metric" ? bar : bar * BAR_TO_PSI),
  weight: (kg, u) => (kg == null ? null : u === "metric" ? kg : kg * 2.20462262),
  speed: (ms) => (ms == null ? null : ms * MS_TO_KN), // currents always in knots
};

export const unitLabel = {
  depth: (u) => (u === "metric" ? "m" : "ft"),
  temp: (u) => (u === "metric" ? "°C" : "°F"),
  pressure: (u) => (u === "metric" ? "bar" : "psi"),
  weight: (u) => (u === "metric" ? "kg" : "lb"),
};

function n(v, digits) { return v == null || Number.isNaN(v) ? "—" : v.toFixed(digits); }

export const fmt = {
  depth: (m, u, d = 0) => `${n(convert.depth(m, u), d)} ${unitLabel.depth(u)}`,
  temp: (c, u, d = 0) => `${n(convert.temp(c, u), d)} ${unitLabel.temp(u)}`,
  pressure: (b, u) => `${n(convert.pressure(b, u), 0)} ${unitLabel.pressure(u)}`,
  weight: (kg, u) => `${n(convert.weight(kg, u), 0)} ${unitLabel.weight(u)}`,
  duration: (s) => (s == null ? "—" : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`),
  knots: (ms) => `${n(convert.speed(ms), 1)} kn`,
};

let _units = null;
export async function getUnits() {
  if (_units) return _units;
  try {
    const r = await fetch("/api/settings");
    _units = r.ok ? (await r.json()).units : "imperial";
  } catch { _units = "imperial"; }
  return _units;
}
