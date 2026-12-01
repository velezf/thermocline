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

// --- the ship-tracking indicator on the map (GET /api/ais/status) ---
const st = (over = {}) => ({ enabled: true, connected: false, vessels: 0, bbox: null, state: "idle",
  last_message_s: null, error: null, retry_in_s: null, ...over });
const view = (status, over = {}) => v.shipStatusView(status, { on: true, zoom: 9, minZoom: 6, ...over });

test("shipStatusView: live with the count and how fresh the last report is", () => {
  assert.deepEqual(view(st({ state: "live", connected: true, vessels: 23, last_message_s: 5 })),
    { tone: "live", label: "Ships live · 23", detail: "AISStream is sending ship positions; the last came 5 s ago." });
});

test("shipStatusView: connecting, retrying with the reason, connected but quiet", () => {
  assert.equal(view(st({ state: "connecting" })).label, "Ships connecting…");
  const retry = view(st({ state: "retrying", error: "TimeoutError: timed out during opening handshake", retry_in_s: 23 }));
  assert.equal(retry.tone, "warn");
  assert.equal(retry.label, "Ships retrying");
  assert.equal(retry.detail, "AISStream didn't answer (TimeoutError: timed out during opening handshake). Trying again in 23 s.");
  const quiet = view(st({ state: "waiting", connected: true }));
  assert.equal(quiet.label, "Ships connected");
  assert.match(quiet.detail, /no ship positions/i);
});

test("shipStatusView: zoomed out, not started, hidden, off or unreachable", () => {
  assert.equal(view(st({ state: "live", connected: true, last_message_s: 5 }), { zoom: 4 }).label, "Ships: zoom in");
  assert.equal(view(st({ state: "idle" })).label, "Ships starting…");
  assert.equal(view(st(), { on: false }), null);
  assert.deepEqual(view({ enabled: false, state: "off" }),
    { tone: "off", label: "Ships off", detail: "Add an AISSTREAM_API_KEY to the server's .env to see live ships." });
  assert.equal(view(null).label, "Ships unavailable");
});

test("shipStatusView: retrying while the next attempt is under way says so", () => {
  const now = view(st({ state: "retrying", error: "TimeoutError: timed out during opening handshake", retry_in_s: null }));
  assert.equal(now.detail, "AISStream didn't answer (TimeoutError: timed out during opening handshake). Trying again now.");
});
