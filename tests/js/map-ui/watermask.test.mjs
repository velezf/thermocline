import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const W = await import(MAP + "watermask.js").catch(() => ({}));

// Frank, 2026-12-01: current particles crossed Grand Cayman. The model's 1/12 degree grid has no
// land there, so particles are kept to OpenStreetMap's water (OpenFreeMap vector tiles).

test("isWaterAt reads the mask's alpha; off the canvas is not water", () => {
  const alpha = new Uint8ClampedArray([0, 255, 255, 0]); // 2 x 2: water at (1,0) and (0,1)
  assert.equal(W.isWaterAt(alpha, 2, 2, 1.6, 0.2), true);
  assert.equal(W.isWaterAt(alpha, 2, 2, 0.1, 0.1), false);
  assert.equal(W.isWaterAt(alpha, 2, 2, 0.4, 1.9), true);
  assert.equal(W.isWaterAt(alpha, 2, 2, -1, 0), false);
  assert.equal(W.isWaterAt(alpha, 2, 2, 5, 1), false);
});

test("waterRings lists every ring of polygon and multipolygon features, holes included", () => {
  const poly = { type: "Feature", geometry: { type: "Polygon", coordinates: [[[0, 0], [1, 0], [1, 1], [0, 0]], [[0.2, 0.2], [0.4, 0.2], [0.4, 0.4], [0.2, 0.2]]] } };
  const multi = { type: "Feature", geometry: { type: "MultiPolygon", coordinates: [[[[5, 5], [6, 5], [6, 6], [5, 5]]], [[[7, 7], [8, 7], [8, 8], [7, 7]]]] } };
  const line = { type: "Feature", geometry: { type: "LineString", coordinates: [[0, 0], [1, 1]] } };
  assert.equal(W.waterRings([poly]).length, 1); // one feature: its outer ring and hole drawn together
  assert.equal(W.waterRings([poly])[0].length, 2);
  assert.equal(W.waterRings([multi]).length, 2);
  assert.equal(W.waterRings([line]).length, 0);
});
