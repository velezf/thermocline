import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const v = await import(MAP + "vessels.js");

function feat(mmsi, lon, lat, props = {}) {
  return { type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] },
    properties: { mmsi, name: "SHIP " + mmsi, sog_kn: 10, cog_deg: 90, heading_deg: null,
      ship_type: 70, updated: "2026-11-29T12:00:00Z", ...props } };
}

test("mergeVessel adds, then updates by mmsi", () => {
  const store = v.createVesselStore();
  assert.equal(v.mergeVessel(store, feat(1, 0, 0), 1000), true);
  assert.equal(v.mergeVessel(store, feat(1, 1, 1, { updated: "2026-11-29T12:01:00Z" }), 2000), true);
  assert.equal(store.size, 1);
  assert.deepEqual(store.get(1).geometry.coordinates, [1, 1]);
});

test("mergeVessel ignores out-of-order (older) reports and junk", () => {
  const store = v.createVesselStore();
  v.mergeVessel(store, feat(1, 1, 1, { updated: "2026-11-29T12:05:00Z" }), 1000);
  assert.equal(v.mergeVessel(store, feat(1, 0, 0, { updated: "2026-11-29T12:00:00Z" }), 2000), false);
  assert.deepEqual(store.get(1).geometry.coordinates, [1, 1]);
  assert.equal(v.mergeVessel(store, { type: "Feature", geometry: null, properties: { mmsi: 2 } }, 0), false);
  assert.equal(v.mergeVessel(store, feat(undefined, 0, 0), 0), false);
  assert.equal(v.mergeVessel(store, null, 0), false);
});

test("pruneVessels drops vessels not heard from within maxAge", () => {
  const store = v.createVesselStore();
  v.mergeVessel(store, feat(1, 0, 0), 0);
  v.mergeVessel(store, feat(2, 0, 0), 50_000);
  assert.equal(v.pruneVessels(store, 60_000, 30_000), 1);
  assert.deepEqual([...store.keys()], [2]);
});

test("vesselsToGeoJSON rotates by heading when valid, else course; flags moving", () => {
  const store = v.createVesselStore();
  v.mergeVessel(store, feat(1, 0, 0, { heading_deg: 45, cog_deg: 90 }), 0);
  v.mergeVessel(store, feat(2, 0, 0, { heading_deg: 511, cog_deg: 200, sog_kn: 0.1 }), 0);
  v.mergeVessel(store, feat(3, 0, 0, { heading_deg: null, cog_deg: null }), 0);
  const fc = v.vesselsToGeoJSON(store);
  assert.equal(fc.type, "FeatureCollection");
  const byId = Object.fromEntries(fc.features.map((f) => [f.properties.mmsi, f.properties]));
  assert.equal(byId[1].rotation, 45);
  assert.equal(byId[1].moving, true);
  assert.equal(byId[2].rotation, 200);
  assert.equal(byId[2].moving, false);
  assert.equal(byId[3].rotation, 0);
});

test("parseVesselEvent parses SSE data and returns null for bad JSON", () => {
  const f = feat(9, 2, 3);
  assert.deepEqual(v.parseVesselEvent(JSON.stringify(f)), f);
  assert.equal(v.parseVesselEvent("{oops"), null);
  assert.equal(v.parseVesselEvent(JSON.stringify({ hello: 1 })), null);
});

test("mergeCollection seeds the store from GET /api/ais/vessels", () => {
  const store = v.createVesselStore();
  const n = v.mergeCollection(store, { type: "FeatureCollection", features: [feat(1, 0, 0), feat(2, 1, 1)] }, 0);
  assert.equal(n, 2);
  assert.equal(v.mergeCollection(store, null, 0), 0);
});
