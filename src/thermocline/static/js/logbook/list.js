// Logbook list helpers: filtering and totals over the visible rows. Pure.
import { normalizeTags, parseInput } from "./edit.js";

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

// --- batch edit (POST /api/dives/edit-bulk, docs/api.md) ---
const BATCH_TEXT = ["buddy", "divemaster", "suit", "tank", "entry"];

// The batch form ({buddy, divemaster, suit, tank, entry, weight, tags}, as typed) -> `changes`:
// blank fields are left out (each dive keeps its own); weight is converted from display
// units to kg; tags become `add_tags` (added to each dive's). Throws on an invalid weight.
export function batchChanges(form, units) {
  const changes = {};
  for (const key of BATCH_TEXT) {
    const v = String(form[key] ?? "").trim();
    if (v) changes[key] = v;
  }
  if (String(form.weight ?? "").trim()) {
    const w = parseInput("weight", form.weight, units);
    if (w.error) throw new Error(`Weight: ${w.error}`);
    changes.weight_kg = w.value;
  }
  const tags = normalizeTags(form.tags ?? "");
  if (tags) changes.add_tags = tags;
  if (form.audience) changes.audience = form.audience;
  return changes;
}

// Shift-click: the ids from the anchor to `id` in list order (just `id` without an anchor).
export function rangeSelect(order, anchor, id) {
  const a = order.indexOf(anchor);
  const b = order.indexOf(id);
  if (a < 0 || b < 0) return [id];
  return order.slice(Math.min(a, b), Math.max(a, b) + 1);
}

// The picker focused on exactly these dives (thermocline.web, `/inbox?dives=`).
export const batchSiteHref = (ids) => `/inbox?dives=${ids.join(",")}`;


// --- tag filter and courses on the logbook list ---

// A row shows when every word of the text filter is in its search text and, with a tag
// filter, it carries that tag exactly (any case).
export function rowVisible(row, query, tag) {
  if (!matches(row.search, query)) return false;
  if (!tag) return true;
  return String(row.tags ?? "").split(",").some((t) => t.trim().toLowerCase() === tag.toLowerCase());
}

// The course form ({course: id | "new", name, agency, instructor}) + selected dive ids ->
// the request (docs/api.md, /api/courses). An existing course keeps its dives and gains
// the selected ones (membership is written as a whole, as for trips); a new one needs a name.
export function courseRequest(form, picked, courses) {
  if (form.course === "new") {
    const name = String(form.name ?? "").trim();
    if (!name) throw new Error("Name the course.");
    return {
      method: "POST", url: "/api/courses",
      body: { name, agency: String(form.agency ?? "").trim(), instructor: String(form.instructor ?? "").trim(), dive_ids: [...picked] },
    };
  }
  const course = courses.find((c) => String(c.id) === String(form.course));
  if (!course) throw new Error("Choose a course.");
  return {
    method: "PATCH", url: `/api/courses/${course.id}`,
    body: { dive_ids: [...new Set([...course.dive_ids, ...picked])] },
  };
}

// The trip form ({trip: id | "new", name}) + selected dive ids -> the request (docs/api.md,
// /api/trips). An existing trip keeps its dives and gains the selected ones (writing
// membership moves them off any other trip); a new one needs a name.
export function tripRequest(form, picked, trips) {
  if (form.trip === "new") {
    const name = String(form.name ?? "").trim();
    if (!name) throw new Error("Name the trip.");
    return { method: "POST", url: "/api/trips", body: { name, dive_ids: [...picked] } };
  }
  const trip = trips.find((t) => String(t.id) === String(form.trip));
  if (!trip) throw new Error("Choose a trip.");
  return {
    method: "PATCH", url: `/api/trips/${trip.id}`,
    body: { dive_ids: [...new Set([...trip.dive_ids, ...picked])] },
  };
}
