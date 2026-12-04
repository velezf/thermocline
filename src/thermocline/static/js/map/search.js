// The picker's search box: local site name matches, POI name search and place search,
// merged into labelled groups; GPS coordinates instead give a new-site pin right there.
import { fmt } from "../units.js";
import { poiKindLabel } from "./format.js";

const norm = (q) => (q ?? "").trim().toLowerCase();

export function isSearchable(q) {
  return norm(q).length >= 2;
}

// Case-insensitive substring match on the name, then on the area or country (ADR 0033):
// names starting with the query first, then other name matches, then area/country matches.
export function matchSites(sites, q, limit = 8) {
  const needle = norm(q);
  if (!needle) return [];
  const rank = (s) => {
    const name = (s.name ?? "").toLowerCase();
    if (name.startsWith(needle)) return 0;
    if (name.includes(needle)) return 1;
    const where = `${s.area ?? ""} ${s.country ?? ""}`.toLowerCase();
    return where.includes(needle) ? 2 : null;
  };
  return (sites ?? [])
    .map((s) => ({ s, r: rank(s) }))
    .filter(({ r }) => r !== null)
    .sort((a, b) => a.r - b.r || a.s.name.localeCompare(b.s.name))
    .slice(0, limit)
    .map(({ s }) => s);
}

function siteItem(site) {
  const where = site.area || site.country;
  // a site someone else added is a shared one (ADR 0055); `mine` is absent on older rows
  const whose = site.mine === false ? "Shared site" : "Your site";
  const sub = [whose, where, site.wishlist ? "wishlist" : null].filter(Boolean).join(" · ");
  return { type: "site", id: site.id, name: site.name, lat: site.lat, lon: site.lon,
    kind: site.kind, sub, site };
}

function poiItem(feature, units) {
  const p = feature.properties ?? {};
  const [lon, lat] = feature.geometry.coordinates;
  const sub = [poiKindLabel(p.kind), p.depth_m != null ? fmt.depth(p.depth_m, units) : null]
    .filter(Boolean).join(" · ");
  return { type: "poi", id: p.id, name: p.name || poiKindLabel(p.kind), lat, lon, kind: p.kind,
    sub, depth_m: p.depth_m ?? null, feature };
}

function placeItem(place) {
  const [head, ...rest] = String(place.name ?? "").split(",");
  return { type: "place", name: head.trim(), sub: rest.join(",").trim(), lat: place.lat,
    lon: place.lon, bbox: place.bbox ?? null };
}

// sources: {sites: [Site] | null, pois: FeatureCollection | null, places: [Place] | null}.
// A null source (endpoint down) simply contributes nothing. Coordinates are the only result.
export function groupSearchResults({ sites, pois, places }, q, units = "metric") {
  const coords = coordinateItem(q);
  if (coords) return [{ key: "coords", label: "Coordinates", items: [coords] }];
  const siteMatches = matchSites(sites, q);
  const takenPoiIds = new Set((sites ?? []).map((s) => s.poi_id).filter((id) => id != null));
  const groups = [
    { key: "sites", label: "Sites", items: siteMatches.map(siteItem) },
    {
      key: "pois",
      label: "Dive spots & wrecks",
      items: (pois?.features ?? [])
        .filter((f) => f?.geometry?.type === "Point" && !takenPoiIds.has(f.properties?.id))
        .map((f) => poiItem(f, units)),
    },
    { key: "places", label: "Places", items: (places ?? []).map(placeItem) },
  ];
  return groups.filter((g) => g.items.length > 0);
}

export function firstResult(groups) {
  return groups.find((g) => g.items.length)?.items[0] ?? null;
}

// Which sources a search event should query. Place search (Nominatim) runs only on an
// explicit Enter for a query not already searched: its usage policy forbids client-side
// auto-complete (ADR 0008). Sites and POIs are local, so typing searches them live.
export function planSearch({ trigger, q, lastPlaceQuery }) {
  if (!isSearchable(q)) return { local: false, places: false };
  if (parseCoordinates(q)) return { local: true, places: false }; // a point, not a place name
  if (trigger === "input") return { local: true, places: false };
  if (norm(q) === norm(lastPlaceQuery)) return { local: false, places: false };
  return { local: true, places: true };
}

// --- GPS coordinates: decimal degrees, degrees and decimal minutes, or degrees, minutes and
// seconds; hemisphere letters before or after each number, or a minus sign; latitude first
// unless the letters say otherwise. Anything else is a name to search for.
const round6 = (v) => Math.round(v * 1e6) / 1e6;
const NUM = String.raw`\d+(?:\.\d+)?`;
const PART = new RegExp(
  String.raw`^([NSEW])?\s*` + // hemisphere before
  String.raw`([+-]?${NUM})(?:\s*°)?` + // degrees
  String.raw`(?:(?:\s+|(?<=°)\s*)(${NUM})(?:\s*')?)?` + // minutes
  String.raw`(?:(?:\s+|(?<=')\s*)(${NUM})(?:\s*")?)?` + // seconds
  String.raw`\s*([NSEW])?$`, // hemisphere after
  "i",
);

function parsePart(text) {
  const m = PART.exec(text.trim());
  if (!m) return null;
  const [, before, degText, minText, secText, after] = m;
  if (before && after) return null;
  const hemi = (before ?? after ?? "").toUpperCase() || null;
  const negative = degText.startsWith("-");
  if (negative && hemi) return null;
  const min = minText ? Number(minText) : 0;
  const sec = secText ? Number(secText) : 0;
  if (min >= 60 || sec >= 60 || ((minText || secText) && degText.includes("."))) return null;
  if (secText && minText?.includes(".")) return null;
  const size = Math.abs(Number(degText)) + min / 60 + sec / 3600;
  return { value: negative || hemi === "S" || hemi === "W" ? -size : size, hemi };
}

// The text of each coordinate: split at the one comma, or at the hemisphere letters, or
// before the second degrees mark's number, or at the space between two plain numbers.
function splitCoordinates(q) {
  if (q.includes(",")) {
    const parts = q.split(",");
    return parts.length === 2 ? parts : null;
  }
  const letters = [...q.matchAll(/[NSEW]/gi)];
  if (letters.length === 2) {
    const cut = /^\s*[NSEW]/i.test(q) ? letters[1].index : letters[0].index + 1;
    return [q.slice(0, cut), q.slice(cut)];
  }
  if (letters.length) return null;
  const marks = [...q.matchAll(/°/g)];
  if (marks.length === 2) {
    const head = q.slice(0, marks[1].index).match(/^(.*?)([+-]?\d+(?:\.\d+)?)\s*$/);
    return head ? [head[1], q.slice(head[1].length)] : null;
  }
  const tokens = q.trim().split(/\s+/);
  return tokens.length === 2 ? tokens : null;
}

const LAT = new Set(["N", "S"]);
const LON = new Set(["E", "W"]);

// "19.3378, -81.3919", "19° 20.268' N, 81° 23.514' W", ... -> {lat, lon}, else null.
export function parseCoordinates(q) {
  const text = String(q ?? "")
    .replace(/[′’]/g, "'").replace(/[″”]|''/g, '"').replace(/º/g, "°").trim();
  if (!text || !/^[\d\s.,+\-°'"NSEW]+$/i.test(text)) return null;
  const parts = splitCoordinates(text);
  if (!parts) return null;
  const [a, b] = parts.map(parsePart);
  if (!a || !b) return null;
  let lat = a;
  let lon = b;
  if (LON.has(a.hemi) || LAT.has(b.hemi)) [lat, lon] = [b, a];
  if ((lat.hemi && !LAT.has(lat.hemi)) || (lon.hemi && !LON.has(lon.hemi))) return null;
  if (Math.abs(lat.value) > 90 || Math.abs(lon.value) > 180) return null;
  return { lat: round6(lat.value), lon: round6(lon.value) };
}

// The search result for coordinates: a new-site pin at exactly that point, or null.
export function coordinateItem(q) {
  const c = parseCoordinates(q);
  return c && { type: "coords", name: `Drop a pin at ${c.lat}, ${c.lon}`, sub: "A new site at these coordinates", ...c };
}
