// Basemaps, all keyless. Every basemap lives in one style and is toggled by visibility so
// overlays survive a basemap switch (setStyle would drop them).
//   Esri World Ocean Base / Reference: services.arcgisonline.com (bathymetry, labels), z0-16.
//   Esri World Imagery: satellite, handy for spotting reefs when dropping a pin.
//   GEBCO: WMS GetMap in EPSG:3857 (wms.gebco.net/mapserv, layer GEBCO_LATEST).
// Not for navigation (GEBCO and Esri ocean terms).

// The URL templates are mirrored as Python constants in thermocline.web (a test keeps the
// two in step) so server-rendered pages can reuse them.
export const BASEMAPS = {
  ocean: {
    label: "Ocean",
    tiles: ["https://services.arcgisonline.com/arcgis/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}"],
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
  tiles: ["https://services.arcgisonline.com/arcgis/rest/services/Ocean/World_Ocean_Reference/MapServer/tile/{z}/{y}/{x}"],
  maxzoom: 13,
  attribution: "Esri, GEBCO, NOAA, National Geographic, Garmin, HERE, Geonames.org, and other contributors",
};

export function normalizeBasemap(key) {
  return Object.hasOwn(BASEMAPS, key) ? key : "ocean";
}

// {layerId: "visible" | "none"} for every basemap layer.
export function basemapVisibility(key) {
  const chosen = normalizeBasemap(key);
  const vis = {};
  for (const k of Object.keys(BASEMAPS)) vis[`base-${k}`] = k === chosen ? "visible" : "none";
  vis["base-ocean-labels"] = chosen === "ocean" ? "visible" : "none";
  return vis;
}

const raster = ({ tiles, maxzoom, attribution }) => ({ type: "raster", tiles, tileSize: 256, maxzoom, attribution });

export function baseStyle(key) {
  const vis = basemapVisibility(key);
  const sources = {};
  const layers = [];
  for (const [k, def] of Object.entries(BASEMAPS)) {
    sources[`base-${k}`] = raster(def);
    layers.push({ id: `base-${k}`, type: "raster", source: `base-${k}`, layout: { visibility: vis[`base-${k}`] } });
  }
  sources["base-ocean-labels"] = raster(OCEAN_LABELS);
  layers.push({ id: "base-ocean-labels", type: "raster", source: "base-ocean-labels",
    layout: { visibility: vis["base-ocean-labels"] } });
  return { version: 8, sources, layers };
}
