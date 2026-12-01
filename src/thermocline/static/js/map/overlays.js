// Overlay layers shared by both pages: your sites (GET /api/sites.geojson) and points of
// interest (GET /api/pois). Each reports availability so the page can hide what's missing.
import { api } from "./api.js";
import { bboxContains, bboxParam, boundsToBbox, padBbox } from "./geo.js";
import { POI_KINDS } from "./format.js";
import { pointerOn } from "./mapcore.js";
import { DIVED, siteFilters } from "./sitefilter.js";
import { debounce } from "./util.js";

const EMPTY = { type: "FeatureCollection", features: [] };

// Layer order (layerorder.js): ocean rasters, then reef zones, then POIs (OVERLAY_ANCHOR) and sites.
import { OVERLAY_ANCHOR } from "./layerorder.js";

export { OVERLAY_ANCHOR };

// --- Your sites: teal = dived (sized by dive count), amber = wishlist only. ---
export function createSitesLayer(map, t, { onClick } = {}) {
  map.addSource("sites", { type: "geojson", data: EMPTY, promoteId: "id" });
  const dived = DIVED;
  map.addLayer({
    id: "sites-halo", type: "circle", source: "sites", filter: dived,
    paint: {
      "circle-color": t.accent, "circle-opacity": 0.22, "circle-blur": 0.8,
      "circle-radius": ["interpolate", ["linear"], ["get", "dive_count"], 1, 14, 10, 24, 40, 34],
    },
  });
  map.addLayer({
    id: "sites", type: "circle", source: "sites",
    paint: {
      "circle-color": ["case", dived, t.accent, t.wish],
      "circle-radius": ["case", dived,
        ["interpolate", ["linear"], ["get", "dive_count"], 1, 6, 10, 10, 40, 15], 5.5],
      "circle-stroke-color": ["case", ["boolean", ["feature-state", "selected"], false], t.foam, t.abyss],
      "circle-stroke-width": ["case", ["boolean", ["feature-state", "selected"], false], 3, 1.5],
    },
  });
  pointerOn(map, ["sites"]);

  let fc = EMPTY;
  let selected = null;
  if (onClick) {
    map.on("click", "sites", (e) => {
      const f = e.features?.[0];
      if (f) onClick(fc.features.find((x) => x.properties.id === f.properties.id) ?? f, e);
    });
  }

  return {
    get data() { return fc; },
    async refresh() {
      const r = await api.get("/api/sites.geojson");
      if (r.ok && r.data?.features) {
        fc = r.data;
        map.getSource("sites").setData(fc);
      }
      return r;
    },
    select(id) {
      if (selected != null) map.setFeatureState({ source: "sites", id: selected }, { selected: false });
      selected = id;
      if (id != null) map.setFeatureState({ source: "sites", id }, { selected: true });
    },
    filter(toggles) {
      const f = siteFilters(toggles);
      map.setFilter("sites", f.sites);
      map.setFilter("sites-halo", f.halo);
    },
    find(id) {
      return fc.features.find((x) => x.properties.id === id) ?? null;
    },
  };
}

// --- Points of interest: refetched on moveend (debounced), filtered by kind toggles. ---
export const POI_MIN_ZOOM = 5;
const POI_CAP = 2000;

export function createPoiLayer(map, { onClick, onStatus } = {}) {
  map.addSource("pois", { type: "geojson", data: EMPTY });
  map.addLayer({
    id: "pois", type: "symbol", source: "pois", minzoom: POI_MIN_ZOOM,
    layout: {
      "icon-image": ["concat", "poi-", ["get", "kind"]],
      "icon-allow-overlap": true,
      "icon-size": ["interpolate", ["linear"], ["zoom"], 5, 0.7, 10, 1],
      "symbol-sort-key": ["match", ["get", "kind"], "divespot", 0, "wreck", 1, 2],
    },
  });
  pointerOn(map, ["pois"]);
  if (onClick) {
    map.on("click", "pois", (e) => {
      // Your own site pins sit on top; a click there belongs to the site, not the POI under it.
      if (map.getLayer("sites") && map.queryRenderedFeatures(e.point, { layers: ["sites"] }).length) return;
      if (e.features?.[0]) onClick(e.features[0], e);
    });
  }

  let kinds = Object.entries(POI_KINDS).filter(([, m]) => m.defaultOn).map(([k]) => k);
  let last = null; // {bbox, kinds, complete}
  let seq = 0;
  let available = true;
  let probed = false;

  async function load() {
    if (!available) return;
    if (map.getZoom() < POI_MIN_ZOOM) {
      // Zoomed out: draw nothing, but check once that the endpoint exists so a missing
      // feature hides its group straight away rather than after the first zoom-in.
      if (!probed) {
        probed = true;
        const r = await api.get("/api/pois", { bbox: "0,0,0.001,0.001" });
        if (!r.ok && [404, 501, 503].includes(r.status)) {
          available = false;
          onStatus?.({ state: "error", status: r.status, error: r.error, permanent: true });
          return;
        }
      }
      onStatus?.({ state: "zoom" });
      return;
    }
    const view = boundsToBbox(map.getBounds().toArray());
    const key = kinds.slice().sort().join(",");
    if (last && last.complete && last.kinds === key && bboxContains(last.bbox, view)) {
      onStatus?.({ state: "ok", count: last.count });
      return;
    }
    if (!kinds.length) {
      map.getSource("pois").setData(EMPTY);
      onStatus?.({ state: "ok", count: 0 });
      return;
    }
    const bbox = padBbox(view, 0.25);
    const mine = ++seq;
    const r = await api.get("/api/pois", { bbox: bboxParam(bbox), kinds: kinds.join(",") });
    if (mine !== seq) return; // a newer request is in flight
    if (!r.ok) {
      // A missing route (404) or a disabled service (503) hides the group for this visit;
      // other errors are treated as transient and retried on the next move.
      if ([404, 501, 503].includes(r.status)) available = false;
      onStatus?.({ state: "error", status: r.status, error: r.error, permanent: !available });
      return;
    }
    const n = r.data?.features?.length ?? 0;
    last = { bbox, kinds: key, complete: n < POI_CAP, count: n };
    map.getSource("pois").setData(r.data);
    onStatus?.({ state: "ok", count: n, capped: n >= POI_CAP });
  }

  const debounced = debounce(load, 450);
  map.on("moveend", debounced);

  return {
    load,
    get kinds() { return kinds; },
    setKinds(next) {
      kinds = next;
      last = null;
      load();
    },
    get available() { return available; },
    // Load the view again even if it was loaded already (new POIs were just fetched).
    reload() {
      last = null;
      return load();
    },
    // Hide POIs that are already one of your sites (site.poi_id), so they are not drawn twice.
    hideIds(ids) {
      const list = [...ids].filter((id) => id != null);
      map.setFilter("pois", list.length ? ["!", ["in", ["get", "id"], ["literal", list]]] : null);
    },
  };
}
