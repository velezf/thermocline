// Reef zones: Allen Coral Atlas geomorphic classes (5 m, tropical reefs worldwide, incl. the
// Caribbean where no free reef-scale depths exist; ADR 0027, 0028). Vector tiles from the
// atlas's GeoServer, coloured here because its WMS refuses styled requests.
import { OVERLAY_ANCHOR, REEF_FILL } from "./layerorder.js";

export { REEF_FILL };
export const REEF_SOURCE = "reef-zones";
export const REEF_SOURCE_LAYER = "geomorphic_data_verbose";
export const REEF_MINZOOM = 12; // a z12 tile in the Keys is ~250 KB; lower zooms get heavy
const ACA_OWS = "https://allencoralatlas.org/geoserver/ows";

// [class_name, colour]: crest and flats warm, slopes teal, lagoons blue.
export const REEF_CLASSES = [
  ["Reef Crest", "#ff7f50"],
  ["Outer Reef Flat", "#e9c46a"],
  ["Inner Reef Flat", "#f4e1a1"],
  ["Terrestrial Reef Flat", "#d9c9a3"],
  ["Reef Slope", "#2a9d8f"],
  ["Sheltered Reef Slope", "#57b8a8"],
  ["Back Reef Slope", "#8ecae6"],
  ["Patch Reefs", "#f28482"],
  ["Small Reef", "#f6bd60"],
  ["Plateau", "#90be6d"],
  ["Shallow Lagoon", "#bde0fe"],
  ["Deep Lagoon", "#7fb3d5"],
];
const FALLBACK = "#c9c9c9";

export function reefSource() {
  const q = new URLSearchParams({ service: "WMS", version: "1.3.0", request: "GetMap", layers: REEF_SOURCE_LAYER,
    styles: "", crs: "EPSG:3857", width: "512", height: "512", format: "application/vnd.mapbox-vector-tile" });
  return { type: "vector", tiles: [`${ACA_OWS}?${q}&bbox={bbox-epsg-3857}`], minzoom: REEF_MINZOOM, maxzoom: 16,
    attribution: "Reef zones: Allen Coral Atlas (CC BY 4.0)" };
}

export function reefLayers() {
  const color = ["match", ["get", "class_name"], ...REEF_CLASSES.flat(), FALLBACK];
  const base = { source: REEF_SOURCE, "source-layer": REEF_SOURCE_LAYER };
  // Fill only: an outline layer would also trace the edges where each vector tile clips a
  // polygon, drawing a grid of tile seams across large reef flats.
  return [
    { id: REEF_FILL, type: "fill", ...base, minzoom: REEF_MINZOOM, paint: { "fill-color": color, "fill-opacity": 0.55 } },
  ];
}

export const reefLegend = () => REEF_CLASSES.map(([label, color]) => ({ label, color }));

// Adds the reef zones below POIs and sites; returns {visible, setVisible}.
export function createReefZones(map, { visible = true } = {}) {
  map.addSource(REEF_SOURCE, reefSource());
  const vis = (on) => (on ? "visible" : "none");
  for (const layer of reefLayers()) {
    map.addLayer({ ...layer, layout: { visibility: vis(visible) } }, map.getLayer(OVERLAY_ANCHOR) ? OVERLAY_ANCHOR : undefined);
  }
  const state = { visible };
  return {
    get visible() { return state.visible; },
    setVisible(on) {
      state.visible = on;
      for (const layer of reefLayers()) map.setLayoutProperty(layer.id, "visibility", vis(on));
    },
  };
}
