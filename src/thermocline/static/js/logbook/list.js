// Logbook list helpers: filtering and totals over the visible rows. Pure.

// True when every whitespace-separated word of `query` occurs in `text` (any case).
export function matches(text, query) {
  const hay = String(text).toLowerCase();
  return String(query).toLowerCase().split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
}

// rows: [{duration_s, max_depth_m, ...}] -> {dives, bottom_s, deepest: row | null}
export function totals(rows) {
  let bottom_s = 0, deepest = null;
  for (const r of rows) {
    bottom_s += r.duration_s || 0;
    if (r.max_depth_m != null && (deepest === null || r.max_depth_m > deepest.max_depth_m)) deepest = r;
  }
  return { dives: rows.length, bottom_s, deepest };
}

// Seconds as h:mm (floored to the minute).
export function hm(seconds) {
  const m = Math.floor((seconds || 0) / 60);
  return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`;
}
