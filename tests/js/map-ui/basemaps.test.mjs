import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const B = await import(MAP + "basemaps.js");

test("there is an Esri ocean basemap with reference labels and attribution", () => {
  const ocean = B.BASEMAPS.ocean;
  assert.match(ocean.tiles[0], /World_Ocean_Base\/MapServer\/tile\/\{z\}\/\{y\}\/\{x\}(\?|$)/);
  assert.match(ocean.attribution, /Esri/);
  assert.match(B.OCEAN_LABELS.tiles[0], /World_Ocean_Reference\/MapServer\/tile\/\{z\}\/\{y\}\/\{x\}(\?|$)/);
});

// Inland past ~z10 the ocean services have no tiles and answer 200 with a grey "Map data
// not yet available" image; blankTile=false makes them answer 404 so nothing is drawn.
test("Esri ocean tiles ask for a 404 instead of the 'not yet available' placeholder", () => {
  assert.match(B.BASEMAPS.ocean.tiles[0], /\?blankTile=false$/);
  assert.match(B.OCEAN_LABELS.tiles[0], /\?blankTile=false$/);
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

// Inland, Esri's ocean map is pale and empty zoomed in (its US tiles stop at z13 and are
// stretched past it), and World Topo hides under it. OpenStreetMap names springs, quarries
// and roads: at Blue Grotto, Williston FL, it is the only one labelling the spring (ADR 0035).
test("a Streets basemap shows OpenStreetMap on its own, to z19, with OSM's attribution", () => {
  const streets = B.BASEMAPS.streets;
  assert.equal(streets.label, "Streets");
  assert.equal(streets.tiles[0], "https://tile.openstreetmap.org/{z}/{x}/{y}.png");
  assert.equal(streets.maxzoom, 19);
  assert.match(streets.attribution,
    /© <a href="https:\/\/www\.openstreetmap\.org\/copyright">OpenStreetMap<\/a> contributors/);
  assert.equal(B.normalizeBasemap("streets"), "streets");
  const vis = B.basemapVisibility("streets");
  assert.deepEqual(Object.keys(vis).filter((id) => vis[id] === "visible"), ["base-streets"]);
  assert.equal(B.basemapVisibility("ocean")["base-streets"], "none");
  const style = B.baseStyle("streets");
  const layer = style.layers.find((l) => l.id === "base-streets");
  assert.equal(style.sources[layer.source].tiles[0], streets.tiles[0]); // plain https, no gap protocol
  assert.equal(style.sources[layer.source].maxzoom, 19);
});

test("the basemap choice reads Ocean, Streets, Satellite, GEBCO", () => {
  assert.deepEqual(Object.values(B.BASEMAPS).map((b) => b.label), ["Ocean", "Streets", "Satellite", "GEBCO"]);
});

test("basemapVisibility falls back to ocean for an unknown key", () => {
  assert.equal(B.normalizeBasemap("nope"), "ocean");
  const vis = B.basemapVisibility("nope");
  assert.equal(vis["base-ocean"], "visible");
  assert.equal(vis["base-ocean-labels"], "visible");
  assert.equal(B.basemapVisibility("gebco")["base-ocean-labels"], "none");
});

// Inland, past z10, ocean tiles are missing (404, above): Esri World Topo underneath fills
// the gaps, so a quarry or crater still has a map. It loads only from z11.
// Frank, 2026-12-01: "right around 3nm on the zoom in for ocean view the screen is black". The
// 256-pixel tiles are asked for one zoom deeper than the map's zoom, so from map zoom 10 the
// ocean source wants z11 tiles, which Esri lacks outside US coasts (Grand Cayman: 404 from z11).
// World Topo must show from map zoom 10, not 11, or nothing draws between the two.
test("the ocean basemap fills gaps with Esri World Topo from map zoom 10 (its z11 tiles)", () => {
  assert.match(B.OCEAN_LAND.tiles[0], /World_Topo_Map\/MapServer\/tile\/\{z\}\/\{y\}\/\{x\}\?blankTile=false$/);
  const ocean = B.baseStyle("ocean");
  const ids = ocean.layers.map((l) => l.id);
  assert.ok(ids.includes("base-ocean-land") && ids.indexOf("base-ocean-land") < ids.indexOf("base-ocean"));
  const land = ocean.layers.find((l) => l.id === "base-ocean-land");
  assert.equal(land.minzoom, 10);
  assert.equal(land.layout.visibility, "visible");
  assert.ok(ocean.sources[land.source].attribution.includes("Esri"));
  assert.equal(B.baseStyle("satellite").layers.find((l) => l.id === "base-ocean-land").layout.visibility, "none");
  // GEBCO uses World Topo too, zoomed in, under its chart hand-off (ADR 0027)
  assert.equal(B.basemapVisibility("gebco")["base-ocean-land"], "visible");
});

// A missing ocean tile (404 without CORS headers) fails in the browser, and MapLibre then
// stretches the coarser parent tile over the gap, hiding World Topo underneath. Fetched
// through the gap protocol, a missing tile loads as a transparent image instead.
const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47];
const bytes = (buf) => [...new Uint8Array(buf)];

test("baseStyle fetches the Esri ocean tiles through the gap protocol; topo stays https", () => {
  const s = B.baseStyle("ocean");
  assert.equal(s.sources["base-ocean"].tiles[0], B.gapTiles(B.BASEMAPS.ocean.tiles[0]));
  assert.match(s.sources["base-ocean"].tiles[0], new RegExp(`^${B.GAP_PROTOCOL}://services\\.arcgisonline\\.com/`));
  assert.match(s.sources["base-ocean-labels"].tiles[0], new RegExp(`^${B.GAP_PROTOCOL}://`));
  assert.match(s.sources["base-ocean-land"].tiles[0], /^https:\/\//);
  assert.equal(B.gapUrl(B.gapTiles("https://x.org/t/1/2/3?blankTile=false")), "https://x.org/t/1/2/3?blankTile=false");
});

test("loadGapTile: a real tile passes through; a 404 or failed fetch becomes a transparent PNG", async () => {
  const tile = new Uint8Array([1, 2, 3]).buffer;
  const ok = await B.loadGapTile("https://x/1", { fetchImpl: async () => new Response(tile, { status: 200 }) });
  assert.deepEqual(bytes(ok), [1, 2, 3]);
  const missing = await B.loadGapTile("https://x/2", { fetchImpl: async () => new Response("no", { status: 404 }) });
  assert.deepEqual(bytes(missing).slice(0, 4), PNG_SIGNATURE);
  const blocked = await B.loadGapTile("https://x/3", { fetchImpl: async () => { throw new TypeError("Failed to fetch"); } });
  assert.deepEqual(bytes(blocked), bytes(missing));
});

test("loadGapTile: a cancelled request still rejects, so MapLibre can drop it", async () => {
  const abort = async () => { throw new DOMException("aborted", "AbortError"); };
  await assert.rejects(B.loadGapTile("https://x/4", { fetchImpl: abort }), { name: "AbortError" });
});

test("installGapProtocol registers the protocol once per MapLibre", async () => {
  const calls = [];
  const gl = { addProtocol: (name, fn) => calls.push([name, fn]) };
  B.installGapProtocol(gl);
  B.installGapProtocol(gl);
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], B.GAP_PROTOCOL);
});

// --- GEBCO zoomed out, NOAA charts zoomed in (ADR 0027) ---
const visible = (style) => Object.fromEntries(style.layers.map((l) => [l.id, l.layout.visibility]));
const layer = (style, id) => style.layers.find((l) => l.id === id);
const chartUnits = (url) => JSON.parse(new URL(url).searchParams.get("display_params"))
  .ECDISParameters.DynamicParameters.Parameter.find((p) => p.name === "DisplayDepthUnits").value;

test("GEBCO hands off at z11 to NOAA charts over the Ocean map and topo", () => {
  const s = B.baseStyle("gebco");
  const v = visible(s);
  assert.equal(layer(s, "base-gebco").maxzoom, B.GEBCO_HANDOFF_ZOOM);
  assert.equal(B.GEBCO_HANDOFF_ZOOM, 11);
  for (const id of ["base-gebco", "base-gebco-chart", "base-gebco-ocean", "base-ocean-land"]) assert.equal(v[id], "visible", id);
  for (const id of ["base-ocean", "base-ocean-labels", "base-satellite"]) assert.equal(v[id], "none", id);
  assert.equal(layer(s, "base-gebco-chart").minzoom, 11);
  assert.equal(layer(s, "base-gebco-ocean").minzoom, 11);
  assert.equal(layer(s, "base-gebco-ocean").source, "base-ocean"); // same tiles as the Ocean map
  const ids = s.layers.map((l) => l.id);
  assert.ok(ids.indexOf("base-ocean-land") < ids.indexOf("base-gebco-ocean"));
  assert.ok(ids.indexOf("base-gebco-ocean") < ids.indexOf("base-gebco-chart")); // chart on top, transparent outside US waters
});

test("the NOAA chart is the Maritime Chart Service export, transparent, by EPSG:3857 bbox", () => {
  const url = B.baseStyle("gebco").sources["base-gebco-chart"].tiles[0];
  assert.match(url, /^https:\/\/gis\.charttools\.noaa\.gov\/arcgis\/rest\/services\/MCS\/NOAAChartDisplay\/MapServer\/exts\/MaritimeChartService\/MapServer\/export\?/);
  const q = new URL(url.replace("{bbox-epsg-3857}", "0,0,1,1")).searchParams;
  assert.equal(q.get("bboxSR"), "3857");
  assert.equal(q.get("transparent"), "true");
  assert.equal(q.get("f"), "image");
  assert.ok(url.includes("bbox={bbox-epsg-3857}"));
  assert.match(B.baseStyle("gebco").sources["base-gebco-chart"].attribution, /NOAA.*not for navigation/i);
});

test("chart soundings follow the units setting (feet by default, like the app)", () => {
  const url = (units) => B.baseStyle("gebco", { units }).sources["base-gebco-chart"].tiles[0].replace("{bbox-epsg-3857}", "0,0,1,1");
  assert.equal(chartUnits(url("metric")), 1);
  assert.equal(chartUnits(url("imperial")), 2);
  assert.equal(chartUnits(url(undefined)), 2);
});

test("the Ocean basemap is untouched by the chart hand-off", () => {
  const v = visible(B.baseStyle("ocean"));
  for (const id of ["base-gebco", "base-gebco-chart", "base-gebco-ocean"]) assert.equal(v[id], "none", id);
  assert.equal(v["base-ocean"], "visible");
  assert.equal(v["base-ocean-labels"], "visible");
});

test("the GEBCO button says what it does when zoomed in", () => {
  assert.match(B.BASEMAPS.gebco.title, /NOAA charts/);
});

// Zoomed in past Esri's imagery (Bonaire has z18, not z19), World Imagery answers 200 with a
// grey "Map data not yet available" tile; with blankTile=false it answers 404, and MapLibre
// keeps the last real tile stretched instead.
test("satellite asks for a 404 instead of the 'not yet available' placeholder", () => {
  assert.match(B.BASEMAPS.satellite.tiles[0], /\/World_Imagery\/MapServer\/tile\/\{z\}\/\{y\}\/\{x\}\?blankTile=false$/);
});

// Esri's current World Imagery is flat water over the Key Largo reef tract past z12; its
// Clarity release still has the reefs. Clarity sits over current imagery from zoom 11, and
// where Clarity has no tile it loads as a gap (transparent), so current imagery shows through.
test("satellite lays Esri's Clarity imagery over current imagery from zoom 11, gaps see through", () => {
  const s = B.baseStyle("satellite");
  const ids = s.layers.map((l) => l.id);
  const clarity = s.layers.find((l) => l.id === "base-satellite-clarity");
  assert.ok(clarity, "a Clarity layer");
  assert.equal(ids.indexOf("base-satellite-clarity"), ids.indexOf("base-satellite") + 1);
  assert.equal(clarity.layout.visibility, "visible");
  assert.equal(clarity.minzoom, 11);
  const src = s.sources[clarity.source];
  assert.equal(src.tiles[0], B.gapTiles(B.SATELLITE_CLARITY.tiles[0]));
  assert.match(B.SATELLITE_CLARITY.tiles[0], /^https:\/\/clarity\.maptiles\.arcgis\.com\/arcgis\/rest\/services\/World_Imagery\/MapServer\/tile\/\{z\}\/\{y\}\/\{x\}\?blankTile=false$/);
  assert.equal(src.maxzoom, 18); // stretched past z18 rather than asking for tiles it lacks
  assert.match(src.attribution, /Esri/);
  for (const key of ["ocean", "streets", "gebco"]) {
    assert.equal(B.basemapVisibility(key)["base-satellite-clarity"], "none", key);
  }
});
