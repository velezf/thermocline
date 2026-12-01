// Where the water is, for particles that belong on it (currents): OpenStreetMap's water polygons
// from OpenFreeMap's keyless vector tiles, drawn into a hidden mask of the view whenever the map
// settles (ADR 0046). The model's 1/12 degree grid misses small islands (Grand Cayman has no land
// cell), so the mask, not the model, says where the coast is.
export const WATER_TILES = "https://tiles.openfreemap.org/planet"; // TileJSON, zoom 0-14
const SOURCE = "watermask";
const LAYER = "watermask-fill";

// Pure: is the mask (alpha per CSS pixel, row-major) water at screen point x, y?
export function isWaterAt(alpha, width, height, x, y) {
  const ix = Math.floor(x);
  const iy = Math.floor(y);
  if (ix < 0 || iy < 0 || ix >= width || iy >= height) return false;
  return alpha[iy * width + ix] > 0;
}

// Pure: GeoJSON features -> one list of rings per polygon (outer ring then holes, [lng, lat]).
export function waterRings(features) {
  const out = [];
  for (const f of features ?? []) {
    const g = f?.geometry;
    if (g?.type === "Polygon") out.push(g.coordinates);
    else if (g?.type === "MultiPolygon") out.push(...g.coordinates);
  }
  return out;
}

export function createWaterMask(map, { onReady } = {}) {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  let alpha = null;
  let size = { w: 0, h: 0 };
  let on = false;
  let stale = true;

  function add() {
    if (!map.getSource(SOURCE)) map.addSource(SOURCE, { type: "vector", url: WATER_TILES });
    // Never seen (opacity 0): it only makes the map load the water tiles for the view.
    if (!map.getLayer(LAYER)) map.addLayer({ id: LAYER, type: "fill", source: SOURCE, "source-layer": "water", paint: { "fill-opacity": 0 } });
  }

  function rebuild() {
    if (!on || !map.getSource(SOURCE) || !map.isSourceLoaded(SOURCE)) return;
    const r = map.getCanvas().getBoundingClientRect();
    size = { w: Math.max(1, Math.round(r.width)), h: Math.max(1, Math.round(r.height)) };
    canvas.width = size.w;
    canvas.height = size.h;
    ctx.clearRect(0, 0, size.w, size.h);
    ctx.fillStyle = "#fff";
    for (const polygon of waterRings(map.querySourceFeatures(SOURCE, { sourceLayer: "water" }))) {
      const path = new Path2D();
      for (const ring of polygon) {
        ring.forEach(([lng, lat], i) => {
          const p = map.project([lng, lat]);
          if (i === 0) path.moveTo(p.x, p.y); else path.lineTo(p.x, p.y);
        });
        path.closePath();
      }
      ctx.fill(path, "evenodd"); // holes are islands
    }
    const data = ctx.getImageData(0, 0, size.w, size.h).data;
    alpha = new Uint8ClampedArray(size.w * size.h);
    for (let i = 0; i < alpha.length; i++) alpha[i] = data[4 * i + 3];
    stale = false;
    onReady?.();
  }

  map.on("moveend", () => { stale = true; alpha = null; });
  map.on("idle", () => { if (on && stale) rebuild(); });
  map.on("sourcedata", (e) => { if (on && e.sourceId === SOURCE && e.isSourceLoaded && stale) rebuild(); });

  return {
    enable() { if (!on) { on = true; stale = true; add(); } },
    disable() { on = false; alpha = null; if (map.getLayer(LAYER)) map.removeLayer(LAYER); if (map.getSource(SOURCE)) map.removeSource(SOURCE); },
    get ready() { return on && alpha != null; },
    isWater(x, y) { return alpha != null && isWaterAt(alpha, size.w, size.h, x, y); },
  };
}
