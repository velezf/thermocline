// Decisions for placing dives on a site in the inbox (POST /api/dives/<id>/site and
// /api/dives/site-bulk, docs/api.md).
import { dayOf, daysBetween } from "./dates.js";
import { distanceLabel } from "./format.js";

// Turn the server's answer into what the UI should do next.
export function interpretSiteResponse(status, body) {
  if (status >= 200 && status < 300 && body) {
    return { kind: "saved", siteId: body.site_id ?? body.site?.id ?? null, dive: body };
  }
  if (status === 409 && body?.error === "nearby" && body.nearby?.length) {
    const nearby = [...body.nearby].sort((a, b) => (a.distance_m ?? 0) - (b.distance_m ?? 0));
    const best = nearby[0];
    return { kind: "nearby", nearby, best,
      prompt: `Same as ${best.name} (${distanceLabel(best.distance_m)})?` };
  }
  if (status === 0) return { kind: "error", message: "Network error" };
  return { kind: "error", message: body?.error || `HTTP ${status}` };
}

const round6 = (v) => Math.round(v * 1e6) / 1e6;

export function buildNewSitePayload({ name, lat, lon, kind = "other", poiId = null, force = false }) {
  const clean = (name ?? "").trim();
  if (!clean) throw new Error("Give the site a name");
  if (!Number.isFinite(lat) || lat < -90 || lat > 90) throw new Error("lat out of range");
  if (!Number.isFinite(lon) || lon < -180 || lon > 180) throw new Error("lon out of range");
  const site = { name: clean, lat: round6(lat), lon: round6(lon), kind };
  if (poiId != null) site.poi_id = poiId;
  return { new_site: site, force: Boolean(force) };
}

// The first selected dive creates/gets the site; the rest follow via site-bulk.
export function splitSelection(ids) {
  return { first: ids.length ? ids[0] : null, rest: ids.slice(1) };
}

export function orderSelection(order, selected) {
  return order.filter((id) => selected.has(id));
}

// After placing `removed`, select the dive that followed the last of them in the list
// (trip memory: carry on down the list), else the nearest one before.
export function nextSelection(order, removed) {
  const gone = new Set(removed);
  const lastIdx = Math.max(-1, ...order.map((id, i) => (gone.has(id) ? i : -1)));
  for (let i = lastIdx + 1; i < order.length; i++) if (!gone.has(order[i])) return order[i];
  for (let i = lastIdx - 1; i >= 0; i--) if (!gone.has(order[i])) return order[i];
  return null;
}

// --- /inbox?dive=<id>: the picker focused on one dive (docs/api.md, Pages) ---

// The focused dive id from the page's query string, or null.
export function parseFocus(search) {
  const raw = new URLSearchParams(search).get("dive");
  return raw != null && /^[1-9]\d*$/.test(raw) ? Number(raw) : null;
}

// A Dive (GET /api/dives/<id>) as a DiveSummary, the shape the inbox list draws.
export function toSummary(dive) {
  const site = dive.site ?? null;
  return {
    id: dive.id, dive_number: dive.dive_number ?? null, start_local: dive.start_local ?? null,
    duration_s: dive.duration_s ?? null, max_depth_m: dive.max_depth_m ?? null,
    min_temp_c: dive.min_temp_c ?? null, site_id: dive.site_id ?? null,
    site_name: site?.name ?? null, lat: site?.lat ?? null, lon: site?.lon ?? null,
  };
}

// The dives the focused picker lists: the target plus that day's other dives at the same
// site (or that day's other unplaced dives), oldest first, so a whole day can move at once.
export function focusDives(target, pool) {
  const day = dayOf(target.start_local);
  const site = target.site_id ?? null;
  const same = (pool ?? []).filter((d) => dayOf(d.start_local) === day && (d.site_id ?? null) === site);
  if (!same.some((d) => d.id === target.id)) same.push(target);
  return same.sort((a, b) => (a.start_local < b.start_local ? -1 : a.start_local > b.start_local ? 1 : a.id - b.id));
}

// `/inbox?dives=a,b` (the logbook's batch Change site) or `?dive=a`: the dive ids, else [].
export function parseFocusList(search) {
  const q = new URLSearchParams(search);
  const raw = q.get("dives") ?? q.get("dive");
  if (raw == null) return [];
  const parts = raw.split(",");
  if (!parts.every((x) => /^[1-9]\d*$/.test(x))) return [];
  return [...new Set(parts.map(Number))];
}

// --- "Use a site": existing sites ranked for the selected dives ---
// Same window as TRIP_WINDOW_DAYS in thermocline/api/view.py (ADR 0007).
export const TRIP_DAYS = 3;
const REASON_RANK = { day: 0, trip: 1, recent: 2, other: 3 };

// [{site, reason: "day" | "trip" | "recent" | "other", day}] for `targets` (DiveSummary-like
// {id, start_local, site_id}), from every dive's site use: a site another dive used the same
// day, then within TRIP_DAYS, then the most recently dived, then the rest by name. A site
// that every target is already on is left out.
export function siteSuggestions({ targets, dives, sites, limit = 8 }) {
  if (!targets?.length) return [];
  const targetIds = new Set(targets.map((d) => d.id));
  const targetDays = targets.map((d) => dayOf(d.start_local)).filter(Boolean);
  const first = targets[0].site_id ?? null;
  const current = first != null && targets.every((d) => d.site_id === first) ? first : null;
  const use = new Map(); // site id -> {latest, gap, gapDay}
  for (const d of dives ?? []) {
    if (d.site_id == null) continue;
    const u = use.get(d.site_id) ?? { latest: "", gap: Infinity, gapDay: null };
    if ((d.start_local ?? "") > u.latest) u.latest = d.start_local;
    const day = dayOf(d.start_local);
    if (!targetIds.has(d.id) && day) {
      for (const t of targetDays) {
        const gap = Math.abs(daysBetween(t, day));
        if (gap < u.gap) Object.assign(u, { gap, gapDay: day });
      }
    }
    use.set(d.site_id, u);
  }
  const ranked = (sites ?? []).filter((site) => site.id !== current).map((site) => {
    const u = use.get(site.id);
    if (u && u.gap === 0) return { site, reason: "day", day: u.gapDay, gap: 0, latest: u.latest };
    if (u && u.gap <= TRIP_DAYS) return { site, reason: "trip", day: u.gapDay, gap: u.gap, latest: u.latest };
    if (u?.latest) return { site, reason: "recent", day: dayOf(u.latest), gap: Infinity, latest: u.latest };
    return { site, reason: "other", day: null, gap: Infinity, latest: "" };
  });
  ranked.sort((a, b) => REASON_RANK[a.reason] - REASON_RANK[b.reason] || a.gap - b.gap
    || (b.latest > a.latest ? 1 : b.latest < a.latest ? -1 : 0) || a.site.name.localeCompare(b.site.name));
  return ranked.slice(0, limit).map(({ site, reason, day }) => ({ site, reason, day }));
}


// --- "Find dive spots here": POIs for the picker's view (POST /api/pois/fetch, ADR 0041) ---
export const FIND_SPOTS_MAX_DEG = 4; // Overpass's limit, OVERPASS_MAX_SPAN_DEG in pois/bbox.py
const SOURCE_NAMES = {
  thediveapi: "TheDiveAPI", divecentres: "World Dive Centres", osm: "OpenStreetMap", noaa: "NOAA charts", wikidata: "Wikidata",
};
// The RapidAPI sources (ADRs 0041, 0043): what they bring, and the period their free plan
// resets by when the response doesn't say.
const QUOTA_SOURCES = { thediveapi: { noun: "sites", period: "day" }, divecentres: { noun: "shops", period: "month" } };
const PERIOD_TEXT = { day: "today", month: "this month" };
const possessive = (name) => (name.endsWith("s") ? `${name}'` : `${name}'s`);
const sourceName = (key) => SOURCE_NAMES[key] ?? key;
const round5 = (v) => Math.round(v * 1e5) / 1e5;
const joinAnd = (items) => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`);

// The view [w, s, e, n] -> the request body; throws when the view is too wide to ask for.
export function findSpotsRequest([w, s, e, n]) {
  if (e - w > FIND_SPOTS_MAX_DEG || n - s > FIND_SPOTS_MAX_DEG) {
    throw new Error(`Zoom in to look for dive spots: the view can be at most ${FIND_SPOTS_MAX_DEG}° across.`);
  }
  return { bbox: [w, s, e, n].map(round5) };
}

const usedUp = (message) => /used up/i.test(String(message ?? ""));
const FEW_LEFT = 3; // TheDiveAPI requests left today worth a warning

// The response {fetched: {source: n}, errors?: {source: message}, notes?: {source:
// {remaining, limit, capped, period}}} -> the toast's text.
export function findSpotsSummary({ fetched = {}, errors = {}, notes = {} } = {}) {
  const found = Object.entries(fetched).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  const total = found.reduce((sum, [, n]) => sum + n, 0);
  const parts = [total
    ? `Found ${total} dive spots, wrecks and shops here: ${found.map(([k, n]) => `${sourceName(k)} ${n}`).join(", ")}.`
    : "No dive spots found here."];
  const quota = Object.entries(QUOTA_SOURCES);
  for (const [key, { noun }] of quota) {
    if (notes[key]?.capped) parts.push(`${sourceName(key)} has more ${noun} here than one press brings: zoom in and press again for the rest.`);
  }
  for (const [key, { period }] of quota) {
    const n = notes[key];
    if (n?.remaining != null) {
      parts.push(`${sourceName(key)}: ${n.remaining} of ${n.limit ?? "?"} free requests left ${PERIOD_TEXT[n.period ?? period]}.`);
    }
  }
  for (const [key, { period }] of quota) {
    if (usedUp(errors[key])) parts.push(`${possessive(sourceName(key))} free requests for ${PERIOD_TEXT[period]} are used up; the others still ran.`);
  }
  const failed = Object.keys(errors).filter((k) => !(k in QUOTA_SOURCES && usedUp(errors[k]))).map(sourceName);
  if (failed.length) parts.push(`${joinAnd(failed)} did not answer.`);
  return parts.join(" ");
}

// The toast's tone for the same response: error when nothing came back, warn for a source
// that failed, a capped area or few requests left, else ok.
export function findSpotsTone({ fetched = {}, errors = {}, notes = {} } = {}) {
  if (!Object.keys(fetched).length) return "error";
  const short = Object.keys(QUOTA_SOURCES).some((k) =>
    notes[k]?.capped || (notes[k]?.remaining != null && notes[k].remaining <= FEW_LEFT));
  return Object.keys(errors).length || short ? "warn" : "ok";
}

// The kinds a press brings that Places can hide (obstructions are off by default and only come
// from NOAA charts) -> a sentence naming the ones switched off, or null.
const DRAWN_KINDS = { divespot: "Dive spots", wreck: "Wrecks", dive_shop: "Dive shops" };
export function hiddenKindsNote(enabled) {
  const off = Object.entries(DRAWN_KINDS).filter(([k]) => !enabled.includes(k)).map(([, label]) => label);
  return off.length ? `${joinAnd(off)} are switched off under Places, so some of these aren't drawn.` : null;
}
