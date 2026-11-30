// Inline-edit value handling: text typed in display units <-> SI for PATCH /api/dives/<id>.
// The conversion factors live only in units.js; the inverse is derived from them.
import { convert } from "../units.js";

const NUMERIC = { depth: 1, weight: 1, pressure: 0 }; // kind -> decimals shown for editing

export function normalizeTags(raw) {
  const seen = new Map();
  for (const t of String(raw).split(",")) {
    const v = t.trim();
    if (v && !seen.has(v.toLowerCase())) seen.set(v.toLowerCase(), v);
  }
  return [...seen.values()].join(", ");
}

// -> {value} (SI, ready to send; null clears) or {error: message}
export function parseInput(kind, raw, units) {
  const s = String(raw ?? "").trim();
  if (kind in NUMERIC) {
    if (!s) return { value: null };
    const n = Number(s.replace(",", "."));
    if (!Number.isFinite(n) || n < 0) return { error: "Enter a positive number" };
    return { value: n / convert[kind](1, units) };
  }
  if (kind === "rating") {
    if (!s) return { value: null };
    if (!/^[0-5]$/.test(s)) return { error: "Rating is 0 to 5" };
    return { value: Number(s) };
  }
  if (kind === "tags") return { value: normalizeTags(s) };
  return { value: s };
}

// SI value -> the text to put in the edit box, in display units.
export function inputValue(kind, si, units) {
  if (si == null || si === "") return "";
  if (kind in NUMERIC) return String(+convert[kind](Number(si), units).toFixed(NUMERIC[kind]));
  return String(si);
}
