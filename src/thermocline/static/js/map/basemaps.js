// Basemaps, all keyless. Every basemap lives in one style and is toggled by visibility so
// overlays survive a basemap switch (setStyle would drop them).
//   Esri World Ocean Base / Reference: services.arcgisonline.com (bathymetry, labels), z0-16.
//     blankTile=false: inland past ~z10 they have no tiles and would answer 200 with a grey
//     "Map data not yet available" image; with it they answer 404 and nothing is drawn.
//   OpenStreetMap (tile.openstreetmap.org), z0-19: roads, towns, springs and quarries, for
//     finding an inland site (ADR 0035). OSMF tile policy: light use, attribution linking the
//     copyright page, no prefetching.
//   Esri World Imagery: satellite, handy for spotting reefs when dropping a pin. blankTile=false:
//     past its imagery (Bonaire stops at z18) a 404, so the last real tile is stretched, not a
//     grey "Map data not yet available". From zoom 11 Esri's Clarity release lies over it: the
//     current release is flat water over the Key Largo reef tract past z12, Clarity is not
//     (ADR 0038).
//   GEBCO: WMS GetMap in EPSG:3857 (wms.gebco.net/mapserv, layer GEBCO_LATEST), a ~450 m grid:
//     zoomed in (from GEBCO_HANDOFF_ZOOM) the GEBCO choice shows NOAA charts in US waters over
//     the Ocean map and World Topo (ADR 0027).
// Not for navigation (GEBCO, Esri ocean and NOAA chart terms).

// The URL templates are mirrored as Python constants in thermocline.web (a test keeps the
// two in step) so server-rendered pages can reuse them.
export const BASEMAPS = {
  ocean: {
    label: "Ocean",
    tiles: ["https://services.arcgisonline.com/arcgis/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}?blankTile=false"],
    maxzoom: 13, // worldwide ~z10, US coasts ~z13; past that MapLibre overzooms
    attribution: "Powered by Esri · Esri, Garmin, GEBCO, NOAA NGDC, and other contributors",
  },
  streets: {
    label: "Streets",
    title: "OpenStreetMap: roads, towns, springs and quarries",
    tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
    maxzoom: 19,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  },
  satellite: {
    label: "Satellite",
    tiles: ["https://services.arcgisonline.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}?blankTile=false"],
    maxzoom: 19,
    attribution: "Powered by Esri · Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community",
  },
  gebco: {
    label: "GEBCO",
    title: "GEBCO bathymetry; zoomed in, NOAA charts in US waters",
    tiles: ["https://wms.gebco.net/mapserv?service=WMS&version=1.3.0&request=GetMap&layers=GEBCO_LATEST&styles=&format=image/png&crs=EPSG:3857&width=256&height=256&bbox={bbox-epsg-3857}"],
    maxzoom: 10,
    attribution: "Imagery reproduced from the GEBCO Grid, GEBCO Compilation Group",
  },
};

// Over current satellite imagery from `minzoom`: Esri's Clarity release (older, sharper; it
// redirects to Esri Wayback where it has no tiles of its own). Fetched through the gap
// protocol, so where it has no tile at a zoom the current imagery underneath shows.
export const SATELLITE_CLARITY = {
  tiles: ["https://clarity.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}?blankTile=false"],
  minzoom: 11,
  maxzoom: 18,
  attribution: "Esri World Imagery (Clarity): Esri, Vantor, Earthstar Geographics, IGN, and the GIS User Community",
};

export const OCEAN_LABELS = {
  tiles: ["https://services.arcgisonline.com/arcgis/rest/services/Ocean/World_Ocean_Reference/MapServer/tile/{z}/{y}/{x}?blankTile=false"],
  maxzoom: 13,
  attribution: "Esri, GEBCO, NOAA, National Geographic, Garmin, HERE, Geonames.org, and other contributors",
};

// Under the ocean basemap: Esri World Topo shows through where ocean tiles are missing
// (inland, and offshore outside US coasts, from tile z11; now a 404 rather than a placeholder),
// so a quarry, a crater or the sea off Grand Cayman has a map. `minzoom` is a map zoom: the
// 256-pixel tiles are asked for one zoom deeper, so map zoom 10 is where the z11 gaps begin.
// Mirrored as LAND_FALLBACK_MINZOOM in thermocline.web (the logbook mini map).
export const OCEAN_LAND = {
  tiles: ["https://services.arcgisonline.com/arcgis/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}?blankTile=false"],
  minzoom: 10,
  maxzoom: 19,
  attribution: "Sources: Esri, HERE, Garmin, Intermap, USGS, NPS, © OpenStreetMap contributors, and the GIS User Community",
};

// NOAA electronic charts (ENC) rendered by NOAA's Maritime Chart Service, one export per tile
// (MapLibre fills {bbox-epsg-3857}). Transparent where NOAA has no chart (outside US waters),
// so the Ocean map underneath shows. DisplayDepthUnits: 1 = metres, 2 = feet (the default).
export const GEBCO_HANDOFF_ZOOM = 11;
const NOAA_CHART_EXPORT = "https://gis.charttools.noaa.gov/arcgis/rest/services/MCS/NOAAChartDisplay/MapServer/exts/MaritimeChartService/MapServer/export";
export const NOAA_CHART = {
  minzoom: GEBCO_HANDOFF_ZOOM,
  maxzoom: 18,
  attribution: "NOAA Office of Coast Survey ENC · not for navigation",
};

export function chartTiles(units = "imperial") {
  const display = JSON.stringify({ ECDISParameters: { version: "10.9.1", DynamicParameters: {
    Parameter: [{ name: "DisplayDepthUnits", value: units === "metric" ? 1 : 2 }] } } });
  return [`${NOAA_CHART_EXPORT}?bbox={bbox-epsg-3857}&bboxSR=3857&imageSR=3857&size=256,256`
    + `&format=png32&transparent=true&f=image&display_params=${encodeURIComponent(display)}`];
}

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

const raster = ({ tiles, maxzoom, attribution }) => ({ type: "raster", tiles, tileSize: 256, maxzoom, attribution });
const gapRaster = (def) => raster({ ...def, tiles: def.tiles.map(gapTiles) });

// Every basemap layer, bottom to top: its source, zoom range and the basemaps it belongs to.
function basemapLayers({ units } = {}) {
  return [
    { id: "base-ocean-land", source: "base-ocean-land", def: raster(OCEAN_LAND), minzoom: OCEAN_LAND.minzoom, on: ["ocean", "gebco"] },
    { id: "base-ocean", source: "base-ocean", def: gapRaster(BASEMAPS.ocean), on: ["ocean"] },
    { id: "base-gebco-ocean", source: "base-ocean", minzoom: GEBCO_HANDOFF_ZOOM, on: ["gebco"] },
    { id: "base-streets", source: "base-streets", def: raster(BASEMAPS.streets), on: ["streets"] },
    { id: "base-satellite", source: "base-satellite", def: raster(BASEMAPS.satellite), on: ["satellite"] },
    { id: "base-satellite-clarity", source: "base-satellite-clarity", def: gapRaster(SATELLITE_CLARITY),
      minzoom: SATELLITE_CLARITY.minzoom, on: ["satellite"] },
    { id: "base-gebco", source: "base-gebco", def: raster(BASEMAPS.gebco), maxzoom: GEBCO_HANDOFF_ZOOM, on: ["gebco"] },
    { id: "base-gebco-chart", source: "base-gebco-chart", def: raster({ ...NOAA_CHART, tiles: chartTiles(units) }),
      minzoom: NOAA_CHART.minzoom, on: ["gebco"] },
    { id: "base-ocean-labels", source: "base-ocean-labels", def: gapRaster(OCEAN_LABELS), on: ["ocean"] },
  ];
}

// {layerId: "visible" | "none"} for every basemap layer.
export function basemapVisibility(key) {
  const chosen = normalizeBasemap(key);
  return Object.fromEntries(basemapLayers().map((l) => [l.id, l.on.includes(chosen) ? "visible" : "none"]));
}

// One style holding every basemap; `units` ("imperial" | "metric") sets chart soundings.
export function baseStyle(key, { units } = {}) {
  const vis = basemapVisibility(key);
  const sources = {};
  const layers = [];
  for (const l of basemapLayers({ units })) {
    if (l.def) sources[l.source] = l.def;
    const layer = { id: l.id, type: "raster", source: l.source, layout: { visibility: vis[l.id] } };
    if (l.minzoom != null) layer.minzoom = l.minzoom;
    if (l.maxzoom != null) layer.maxzoom = l.maxzoom;
    layers.push(layer);
  }
  return { version: 8, sources, layers };
}
