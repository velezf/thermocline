import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const R = await import(MAP + "reefs.js");
const O = await import(MAP + "layerorder.js"); // pure: overlays.js needs MapLibre

test("reef zones are Allen Coral Atlas vector tiles by EPSG:3857 bbox, from z12", () => {
  const src = R.reefSource();
  assert.equal(src.type, "vector");
  const url = src.tiles[0];
  assert.match(url, /^https:\/\/allencoralatlas\.org\/geoserver\/ows\?/);
  const q = new URL(url.replace("{bbox-epsg-3857}", "0,0,1,1")).searchParams;
  assert.equal(q.get("request"), "GetMap");
  assert.equal(q.get("layers"), R.REEF_SOURCE_LAYER);
  assert.equal(q.get("format"), "application/vnd.mapbox-vector-tile");
  assert.equal(q.get("crs"), "EPSG:3857");
  assert.ok(url.includes("bbox={bbox-epsg-3857}"));
  assert.equal(src.minzoom, 12);
  assert.match(src.attribution, /Allen Coral Atlas/);
});

test("every geomorphic class has a colour; unknown classes get a fallback", () => {
  const [fill] = R.reefLayers();
  assert.equal(fill.id, R.REEF_FILL);
  assert.equal(fill["source-layer"], R.REEF_SOURCE_LAYER);
  const expr = fill.paint["fill-color"];
  assert.deepEqual(expr.slice(0, 2), ["match", ["get", "class_name"]]);
  const mapped = expr.slice(2, -1).filter((_, i) => i % 2 === 0);
  for (const name of ["Reef Crest", "Reef Slope", "Sheltered Reef Slope", "Outer Reef Flat", "Inner Reef Flat",
    "Back Reef Slope", "Shallow Lagoon", "Deep Lagoon", "Plateau", "Patch Reefs", "Terrestrial Reef Flat", "Small Reef"]) {
    assert.ok(mapped.includes(name), name);
  }
  assert.match(expr.at(-1), /^#/);
});

test("the legend lists the classes with their map colours", () => {
  const legend = R.reefLegend();
  const [fill] = R.reefLayers();
  const expr = fill.paint["fill-color"];
  for (const { label, color } of legend) assert.equal(expr[expr.indexOf(label) + 1], color, label);
  assert.ok(legend.length >= 8);
});

test("createReefZones adds the source and layers below sites/POIs and toggles them", () => {
  const calls = [];
  const fake = { layers: new Set(["pois"]),
    addSource: (id, def) => calls.push(["source", id, def.type]),
    addLayer: (layer, before) => { calls.push(["layer", layer.id, before]); fake.layers.add(layer.id); },
    getLayer: (id) => (fake.layers.has(id) ? { id } : undefined),
    setLayoutProperty: (id, k, v) => calls.push(["vis", id, v]) };
  const reefs = R.createReefZones(fake, { visible: false });
  assert.deepEqual(calls[0], ["source", R.REEF_SOURCE, "vector"]);
  assert.ok(calls.filter((c) => c[0] === "layer").every((c) => c[2] === O.OVERLAY_ANCHOR));
  reefs.setVisible(true);
  assert.ok(calls.some((c) => c[0] === "vis" && c[1] === R.REEF_FILL && c[2] === "visible"));
  assert.equal(reefs.visible, true);
});

test("ocean rasters go under the reef zones when present, else under POIs", () => {
  const map = (ids) => ({ getLayer: (id) => (ids.includes(id) ? { id } : undefined) });
  assert.equal(O.rasterAnchor(map(["pois", R.REEF_FILL])), R.REEF_FILL);
  assert.equal(O.rasterAnchor(map(["pois"])), "pois");
  assert.equal(O.rasterAnchor(map([])), undefined);
});
