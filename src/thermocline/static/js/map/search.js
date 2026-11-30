// The picker's search box: local site name matches, POI name search and place search,
// merged into labelled groups.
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
  const sub = ["Your site", where, site.wishlist ? "wishlist" : null].filter(Boolean).join(" · ");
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
// A null source (endpoint down) simply contributes nothing.
export function groupSearchResults({ sites, pois, places }, q, units = "metric") {
  const siteMatches = matchSites(sites, q);
  const takenPoiIds = new Set((sites ?? []).map((s) => s.poi_id).filter((id) => id != null));
  const groups = [
    { key: "sites", label: "Your sites", items: siteMatches.map(siteItem) },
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
  if (trigger === "input") return { local: true, places: false };
  if (norm(q) === norm(lastPlaceQuery)) return { local: false, places: false };
  return { local: true, places: true };
}
