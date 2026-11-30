import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const B = await import(MAP + "basemaps.js");

test("there is an Esri ocean basemap with reference labels and attribution", () => {
  const ocean = B.BASEMAPS.ocean;
  assert.match(ocean.tiles[0], /World_Ocean_Base\/MapServer\/tile\/\{z\}\/\{y\}\/\{x\}$/);
  assert.match(ocean.attribution, /Esri/);
  assert.match(B.OCEAN_LABELS.tiles[0], /World_Ocean_Reference\/MapServer\/tile\/\{z\}\/\{y\}\/\{x\}$/);
});

test("GEBCO is a WMS GetMap in EPSG:3857 using MapLibre's bbox placeholder", () => {
  const url = B.BASEMAPS.gebco.tiles[0];
  assert.match(url, /^https:\/\/wms\.gebco\.net\/mapserv\?/);
  assert.match(url, /bbox=\{bbox-epsg-3857\}/);
  assert.match(url, /crs=EPSG:3857/i);
  assert.match(B.BASEMAPS.gebco.attribution, /GEBCO/);
});

test("baseStyle holds every basemap, only the chosen one visible", () => {
  const style = B.baseStyle("satellite");
  assert.equal(style.version, 8);
  const vis = Object.fromEntries(style.layers.map((l) => [l.id, l.layout.visibility]));
  assert.equal(vis["base-satellite"], "visible");
  assert.equal(vis["base-ocean"], "none");
  assert.equal(vis["base-gebco"], "none");
  for (const l of style.layers) assert.ok(style.sources[l.source], l.source);
});

test("basemapVisibility falls back to ocean for an unknown key", () => {
  assert.equal(B.normalizeBasemap("nope"), "ocean");
  const vis = B.basemapVisibility("nope");
  assert.equal(vis["base-ocean"], "visible");
  assert.equal(vis["base-ocean-labels"], "visible");
  assert.equal(B.basemapVisibility("gebco")["base-ocean-labels"], "none");
});
