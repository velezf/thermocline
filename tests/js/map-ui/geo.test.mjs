import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const geo = await import(MAP + "geo.js");

test("boundsToBbox turns MapLibre [[w,s],[e,n]] into [w,s,e,n]", () => {
  assert.deepEqual(geo.boundsToBbox([[-81.2, 24.5], [-80.1, 25.4]]), [-81.2, 24.5, -80.1, 25.4]);
});

test("boundsToBbox clamps latitude and wraps longitude into -180..180", () => {
  assert.deepEqual(geo.boundsToBbox([[190, -95], [200, 95]]), [-170, -90, -160, 90]);
});

test("boundsToBbox widens to the whole world when the view spans 360 degrees or more", () => {
  assert.deepEqual(geo.boundsToBbox([[-400, -10], [100, 10]]), [-180, -10, 180, 10]);
});

test("boundsToBbox widens to full longitude when the view crosses the antimeridian", () => {
  assert.deepEqual(geo.boundsToBbox([[170, -20], [190, -10]]), [-180, -20, 180, -10]);
});

test("bboxParam rounds to 4 decimals and joins with commas", () => {
  assert.equal(geo.bboxParam([-81.123456, 24.5, -80.1, 25.400049]), "-81.1235,24.5,-80.1,25.4");
});

test("bboxContains is true only when inner lies inside outer", () => {
  assert.equal(geo.bboxContains([-10, -10, 10, 10], [-1, -1, 1, 1]), true);
  assert.equal(geo.bboxContains([-10, -10, 10, 10], [-11, -1, 1, 1]), false);
  assert.equal(geo.bboxContains(null, [0, 0, 1, 1]), false);
});

test("padBbox grows each side by a fraction of the span, clamped to the world", () => {
  assert.deepEqual(geo.padBbox([0, 0, 10, 10], 0.5), [-5, -5, 15, 15]);
  assert.deepEqual(geo.padBbox([170, 80, 180, 90], 1), [160, 70, 180, 90]);
});

test("distanceM uses great-circle distance", () => {
  assert.equal(geo.distanceM(0, 0, 0, 0), 0);
  const d = geo.distanceM(0, 0, 0, 1); // one degree of longitude at the equator
  assert.ok(Math.abs(d - 111195) < 50, `got ${d}`);
});

test("geojsonBbox spans point features and is null for an empty collection", () => {
  const fc = { type: "FeatureCollection", features: [
    { type: "Feature", geometry: { type: "Point", coordinates: [-80, 25] }, properties: {} },
    { type: "Feature", geometry: { type: "Point", coordinates: [-79, 26] }, properties: {} },
    { type: "Feature", geometry: null, properties: {} },
  ] };
  assert.deepEqual(geo.geojsonBbox(fc), [-80, 25, -79, 26]);
  assert.equal(geo.geojsonBbox({ type: "FeatureCollection", features: [] }), null);
  assert.equal(geo.geojsonBbox(null), null);
});
