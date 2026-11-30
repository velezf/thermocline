// Basemaps, all keyless. Every basemap lives in one style and is toggled by visibility so
// overlays survive a basemap switch (setStyle would drop them).
//   Esri World Ocean Base / Reference: services.arcgisonline.com (bathymetry, labels), z0-16.
//     blankTile=false: inland past ~z10 they have no tiles and would answer 200 with a grey
//     "Map data not yet available" image; with it they answer 404 and nothing is drawn.
//   Esri World Imagery: satellite, handy for spotting reefs when dropping a pin.
//   GEBCO: WMS GetMap in EPSG:3857 (wms.gebco.net/mapserv, layer GEBCO_LATEST).
// Not for navigation (GEBCO and Esri ocean terms).

// The URL templates are mirrored as Python constants in thermocline.web (a test keeps the
// two in step) so server-rendered pages can reuse them.
export const BASEMAPS = {
  ocean: {
    label: "Ocean",
    tiles: ["https://services.arcgisonline.com/arcgis/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}?blankTile=false"],
    maxzoom: 13, // worldwide ~z10, US coasts ~z13; past that MapLibre overzooms
    attribution: "Powered by Esri · Esri, Garmin, GEBCO, NOAA NGDC, and other contributors",
  },
  satellite: {
    label: "Satellite",
    tiles: ["https://services.arcgisonline.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
    maxzoom: 19,
    attribution: "Powered by Esri · Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community",
  },
  gebco: {
    label: "GEBCO",
    tiles: ["https://wms.gebco.net/mapserv?service=WMS&version=1.3.0&request=GetMap&layers=GEBCO_LATEST&styles=&format=image/png&crs=EPSG:3857&width=256&height=256&bbox={bbox-epsg-3857}"],
    maxzoom: 10,
    attribution: "Imagery reproduced from the GEBCO Grid, GEBCO Compilation Group",
  },
};

export const OCEAN_LABELS = {
  tiles: ["https://services.arcgisonline.com/arcgis/rest/services/Ocean/World_Ocean_Reference/MapServer/tile/{z}/{y}/{x}?blankTile=false"],
  maxzoom: 13,
  attribution: "Esri, GEBCO, NOAA, National Geographic, Garmin, HERE, Geonames.org, and other contributors",
};

// Under the ocean basemap: Esri World Topo shows through where ocean tiles are missing
// (inland past ~z10, now a 404 rather than a placeholder), so a quarry or crater has a map.
// Loads only from `minzoom`, where those gaps begin.
export const OCEAN_LAND = {
  tiles: ["https://services.arcgisonline.com/arcgis/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}?blankTile=false"],
  minzoom: 11,
  maxzoom: 19,
  attribution: "Sources: Esri, HERE, Garmin, Intermap, USGS, NPS, © OpenStreetMap contributors, and the GIS User Community",
};

// --- Gap protocol: a missing ocean tile loads as a transparent image ---
// Esri answers a missing (inland) ocean tile with 404 and no CORS headers, so the browser
// reports a failed tile, and MapLibre keeps stretching the coarser parent over it, hiding
// World Topo underneath. Ocean tiles are fetched through this protocol instead: a real tile
// passes through, anything else becomes a 1x1 transparent PNG that counts as loaded.
export const GAP_PROTOCOL = "tc-gap";
export const gapTiles = (url) => url.replace(/^https:\/\//, `${GAP_PROTOCOL}://`);
export const gapUrl = (url) => url.replace(new RegExp(`^${GAP_PROTOCOL}://`), "https://");
const EMPTY_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR4nGNgAAIAAAUAAXpeqz8AAAAASUVORK5CYII=";

function emptyTile() {
  return Uint8Array.from(atob(EMPTY_PNG), (c) => c.charCodeAt(0)).buffer;
}

export async function loadGapTile(url, { signal, fetchImpl = (...a) => globalThis.fetch(...a) } = {}) {
  let resp;
  try {
    resp = await fetchImpl(url, { signal });
  } catch (err) {
    if (err?.name === "AbortError") throw err; // cancelled: let MapLibre drop it
    return emptyTile(); // 404 without CORS headers, or offline
  }
  return resp.ok ? resp.arrayBuffer() : emptyTile();
}

const installed = new WeakSet();
export function installGapProtocol(maplibregl) {
  if (installed.has(maplibregl)) return;
  installed.add(maplibregl);
  maplibregl.addProtocol(GAP_PROTOCOL, async (params, abortController) =>
    ({ data: await loadGapTile(gapUrl(params.url), { signal: abortController?.signal }) }));
}

export function normalizeBasemap(key) {
  return Object.hasOwn(BASEMAPS, key) ? key : "ocean";
}

// {layerId: "visible" | "none"} for every basemap layer.
export function basemapVisibility(key) {
  const chosen = normalizeBasemap(key);
  const vis = {};
  for (const k of Object.keys(BASEMAPS)) vis[`base-${k}`] = k === chosen ? "visible" : "none";
  vis["base-ocean-labels"] = chosen === "ocean" ? "visible" : "none";
  vis["base-ocean-land"] = chosen === "ocean" ? "visible" : "none";
  return vis;
}

const raster = ({ tiles, maxzoom, attribution }) => ({ type: "raster", tiles, tileSize: 256, maxzoom, attribution });
const gapRaster = (def) => raster({ ...def, tiles: def.tiles.map(gapTiles) });

export function baseStyle(key) {
  const vis = basemapVisibility(key);
  const sources = {};
  const layers = [];
  sources["base-ocean-land"] = raster(OCEAN_LAND);
  layers.push({ id: "base-ocean-land", type: "raster", source: "base-ocean-land", minzoom: OCEAN_LAND.minzoom,
    layout: { visibility: vis["base-ocean-land"] } });
  for (const [k, def] of Object.entries(BASEMAPS)) {
    sources[`base-${k}`] = k === "ocean" ? gapRaster(def) : raster(def);
    layers.push({ id: `base-${k}`, type: "raster", source: `base-${k}`, layout: { visibility: vis[`base-${k}`] } });
  }
  sources["base-ocean-labels"] = gapRaster(OCEAN_LABELS);
  layers.push({ id: "base-ocean-labels", type: "raster", source: "base-ocean-labels",
    layout: { visibility: vis["base-ocean-labels"] } });
  return { version: 8, sources, layers };
}
