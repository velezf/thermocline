// Overlay order, bottom to top: basemaps, ocean rasters, reef zones, then POIs and your sites.
// DOM- and MapLibre-free, so node --test can load it (overlays.js imports MapLibre).
export const OVERLAY_ANCHOR = "pois";
export const REEF_FILL = "reef-zones-fill";

// Where an ocean raster goes: under the reef zones when present, else under POIs.
export function rasterAnchor(map) {
  for (const id of [REEF_FILL, OVERLAY_ANCHOR]) if (map.getLayer(id)) return id;
  return undefined;
}
