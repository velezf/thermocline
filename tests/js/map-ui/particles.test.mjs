import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const P = await import(MAP + "particles.js").catch(() => ({}));

// A 3 x 2 field: u = column index, v = row index (south row first), as the server encodes it.
function payload({ width = 3, height = 2, lon0 = 0, lat0 = 10, dlon = 1, dlat = 1 } = {}) {
  const bytes = [];
  // values use bytes 1..255; byte 0 is "no data" (land under currents)
  for (let r = 0; r < height; r++) for (let c = 0; c < width; c++) bytes.push(1 + Math.round((c / (width - 1)) * 254), 1 + Math.round((r / (height - 1)) * 254));
  return { width, height, lon0, lat0, dlon, dlat, uMin: 0, uMax: width - 1, vMin: 0, vMax: height - 1,
    data: Buffer.from(bytes).toString("base64") };
}

test("decodeField turns the bytes back into u and v", () => {
  const f = P.decodeField(payload());
  assert.equal(f.u.length, 6);
  assert.deepEqual([...f.u].map((x) => +x.toFixed(2)), [0, 1, 2, 0, 1, 2]);
  assert.deepEqual([...f.v].map((x) => +x.toFixed(2)), [0, 0, 0, 1, 1, 1]);
  assert.equal(f.global, false);
});

test("sampleField interpolates between grid points and is null outside a regional grid", () => {
  const f = P.decodeField(payload());
  const [u, v] = P.sampleField(f, 0.5, 10.5);
  assert.ok(Math.abs(u - 0.5) < 0.02 && Math.abs(v - 0.5) < 0.02);
  assert.equal(P.sampleField(f, 5, 10.5), null);
  assert.equal(P.sampleField(f, 1, 30), null);
});

test("sampleField wraps a global grid across 180 degrees", () => {
  const f = P.decodeField(payload({ width: 360, height: 2, lon0: 0, lat0: 0, dlon: 1 }));
  assert.equal(f.global, true);
  const east = P.sampleField(f, 359.5, 0.5);
  const west = P.sampleField(f, -0.5, 0.5); // the same place
  assert.ok(Math.abs(east[0] - west[0]) < 1e-6);
  // between column 359 (u = 359) and column 0 (u = 0): halfway
  assert.ok(Math.abs(east[0] - 179.5) < 1);
});

test("viewTransform maps the screen to longitude and latitude and back (Web Mercator)", () => {
  const view = P.viewTransform({ west: -82, south: 18, east: -80, north: 20 }, 800, 600);
  assert.deepEqual(view.toLngLat(0, 0).map((x) => +x.toFixed(6)), [-82, 20]);
  assert.deepEqual(view.toLngLat(800, 600).map((x) => +x.toFixed(6)), [-80, 18]);
  const [x, y] = view.toScreen(-81.39, 19.31);
  const [lng, lat] = view.toLngLat(x, y);
  assert.ok(Math.abs(lng + 81.39) < 1e-9 && Math.abs(lat - 19.31) < 1e-9);
  assert.ok(view.toLngLat(400, 300)[1] > 18.999 && view.toLngLat(400, 300)[1] < 19.01); // mercator, not linear
});

test("step moves a particle with the flow; screen y grows downward", () => {
  assert.deepEqual(P.step([100, 100], [2, 1], 0.5), [101, 99.5]);
});

test("speedColor picks the legend stop for a speed; particleCount scales with the canvas", () => {
  const legend = { min: 0, max: 20, colors: ["#000001", "#000002", "#000003"] };
  assert.equal(P.speedColor(0, legend), "#000001");
  assert.equal(P.speedColor(10, legend), "#000002");
  assert.equal(P.speedColor(99, legend), "#000003");
  assert.equal(P.particleCount(10, 10), 300);
  assert.equal(P.particleCount(1060, 865), 1019);
  assert.equal(P.particleCount(5000, 5000), 3000);
});

test("fieldTimeLabel says when a field is valid, in UTC", () => {
  assert.equal(P.fieldTimeLabel("2026-12-01T21:00:00Z"), "1 Dec 21:00 UTC");
  assert.equal(P.fieldTimeLabel("2025-06-18T12:00:00Z"), "18 Jun 12:00 UTC");
  assert.equal(P.fieldTimeLabel(null), "");
});


test("decodeField reads byte 0 as no data", () => {
  const p = payload();
  const raw = Buffer.from(p.data, "base64");
  raw[2] = 0; raw[3] = 0; // the cell at column 1, row 0 is land
  const f = P.decodeField({ ...p, data: raw.toString("base64") });
  assert.ok(Number.isNaN(f.u[1]) && Number.isNaN(f.v[1]));
});

// Frank, 2026-12-01: "do the wave particles not plot around land?" They died within a grid
// cell (~9 km) of any land cell; near the coast they now blend the corners that are water.
test("sampleField next to land blends the water corners; only all-land is no current", () => {
  // 2 x 2 grid: u = 1 everywhere, except the north-east corner is land
  const bytes = [255, 128, 255, 128, 255, 128, 0, 0];
  const f = P.decodeField({ width: 2, height: 2, lon0: 0, lat0: 0, dlon: 1, dlat: 1, uMin: 0, uMax: 1, vMin: -1, vMax: 1,
    data: Buffer.from(bytes).toString("base64") });
  const near = P.sampleField(f, 0.9, 0.9); // right beside the land corner
  assert.ok(near !== null);
  assert.ok(Math.abs(near[0] - 1) < 1e-6 && Math.abs(near[1]) < 0.01); // the water corners' current
  const allLand = P.decodeField({ width: 2, height: 2, lon0: 0, lat0: 0, dlon: 1, dlat: 1, uMin: 0, uMax: 1, vMin: -1, vMax: 1,
    data: Buffer.from([0, 0, 0, 0, 0, 0, 0, 0]).toString("base64") });
  assert.equal(P.sampleField(allLand, 0.5, 0.5), null);
});

test("regionFor asks for the view padded and rounded out to whole degrees, or says it is too wide", () => {
  assert.deepEqual(P.regionFor({ west: -81.4, south: 19.2, east: -80.9, north: 19.5 }),
    { bbox: [-82, 19, -80, 20], tooWide: false });
  assert.equal(P.regionFor({ west: -100, south: 10, east: -60, north: 30 }).tooWide, true);
  const north = P.regionFor({ west: 0, south: 85, east: 2, north: 89.9 });
  assert.ok(north.bbox[3] <= 90 && north.bbox[1] >= -90);
});
