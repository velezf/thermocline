import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const p = await import(MAP + "placing.js");

test("interpretSiteResponse: 200 with a Dive is saved, site id from site_id or site.id", () => {
  assert.deepEqual(p.interpretSiteResponse(200, { id: 3, site_id: 9 }),
    { kind: "saved", siteId: 9, dive: { id: 3, site_id: 9 } });
  assert.equal(p.interpretSiteResponse(200, { id: 3, site: { id: 4 } }).siteId, 4);
});

test("interpretSiteResponse: 409 nearby asks to confirm, nearest first", () => {
  const body = { error: "nearby", nearby: [
    { id: 2, name: "Far", distance_m: 140 }, { id: 1, name: "Near", distance_m: 35.4 }] };
  const r = p.interpretSiteResponse(409, body);
  assert.equal(r.kind, "nearby");
  assert.deepEqual(r.nearby.map((n) => n.id), [1, 2]);
  assert.equal(r.best.name, "Near");
  assert.equal(r.prompt, "Same as Near (35 m)?");
});

test("interpretSiteResponse: other errors carry the server message", () => {
  assert.deepEqual(p.interpretSiteResponse(400, { error: "lat out of range" }),
    { kind: "error", message: "lat out of range" });
  assert.deepEqual(p.interpretSiteResponse(409, { error: "nearby", nearby: [] }),
    { kind: "error", message: "nearby" });
  assert.deepEqual(p.interpretSiteResponse(0, null), { kind: "error", message: "Network error" });
  assert.deepEqual(p.interpretSiteResponse(404, null), { kind: "error", message: "HTTP 404" });
});

test("buildNewSitePayload trims, rounds and includes poi_id/force only when given", () => {
  assert.deepEqual(p.buildNewSitePayload({ name: "  Blue Hole ", lat: 17.3160123456,
    lon: -87.5347123456, kind: "wall" }),
  { new_site: { name: "Blue Hole", lat: 17.316012, lon: -87.534712, kind: "wall" }, force: false });
  assert.deepEqual(p.buildNewSitePayload({ name: "Benwood", lat: 25, lon: -80, kind: "wreck",
    poiId: 51, force: true }),
  { new_site: { name: "Benwood", lat: 25, lon: -80, kind: "wreck", poi_id: 51 }, force: true });
});

test("buildNewSitePayload rejects a blank name or bad coordinates", () => {
  assert.throws(() => p.buildNewSitePayload({ name: "  ", lat: 1, lon: 1 }), /name/i);
  assert.throws(() => p.buildNewSitePayload({ name: "x", lat: 91, lon: 1 }), /lat/i);
  assert.throws(() => p.buildNewSitePayload({ name: "x", lat: 1, lon: NaN }), /lon/i);
});

test("splitSelection: the first dive gets the site, the rest are bulk-assigned", () => {
  assert.deepEqual(p.splitSelection([5, 3, 9]), { first: 5, rest: [3, 9] });
  assert.deepEqual(p.splitSelection([5]), { first: 5, rest: [] });
  assert.deepEqual(p.splitSelection([]), { first: null, rest: [] });
});

test("nextSelection picks the dive after the last placed one, else the one before", () => {
  const order = [1, 2, 3, 4, 5];
  assert.equal(p.nextSelection(order, [2, 3]), 4);
  assert.equal(p.nextSelection(order, [5]), 4);
  assert.equal(p.nextSelection(order, [1, 2, 3, 4, 5]), null);
  assert.equal(p.nextSelection(order, [3, 1]), 4);
  assert.equal(p.nextSelection([], [1]), null);
});

test("orderSelection keeps selected ids in list order", () => {
  assert.deepEqual(p.orderSelection([1, 2, 3, 4], new Set([4, 2])), [2, 4]);
});

// --- /inbox?dive=<id>: the picker focused on one dive (Change site / Place this dive) ---

test("parseFocus: a positive integer dive id, else null", () => {
  assert.equal(p.parseFocus("?dive=37"), 37);
  assert.equal(p.parseFocus("?x=1&dive=5"), 5);
  for (const q of ["", "?dive=", "?dive=0", "?dive=-3", "?dive=1.5", "?dive=abc", "?site=4"]) {
    assert.equal(p.parseFocus(q), null, q);
  }
});

test("toSummary: a Dive (GET /api/dives/<id>) as an inbox row (DiveSummary)", () => {
  const dive = { id: 37, dive_number: 6, start_local: "2024-05-18T14:47:00", duration_s: 539,
    max_depth_m: 8.8, min_temp_c: 8.3, site_id: 4, buddy: "x",
    site: { id: 4, name: "Molasses Reef", lat: 25.01, lon: -80.37 } };
  assert.deepEqual(p.toSummary(dive), { id: 37, dive_number: 6, start_local: "2024-05-18T14:47:00",
    duration_s: 539, max_depth_m: 8.8, min_temp_c: 8.3, site_id: 4,
    site_name: "Molasses Reef", lat: 25.01, lon: -80.37 });
  assert.deepEqual(
    [p.toSummary({ id: 2, site_id: null, site: null }).site_name, p.toSummary({ id: 2 }).lat],
    [null, null]);
});

test("focusDives: that day's dives at the same site (or all unplaced), oldest first", () => {
  const target = { id: 37, start_local: "2024-05-18T14:47:00", site_id: 4 };
  const pool = [ // GET /api/dives?site_id=4 order: newest first
    { id: 40, start_local: "2024-06-02T10:00:00", site_id: 4 },
    { id: 37, start_local: "2024-05-18T14:47:00", site_id: 4 },
    { id: 33, start_local: "2024-05-18T12:47:11", site_id: 4 },
    { id: 9, start_local: "2024-05-18T09:00:00", site_id: 7 },
    { id: 32, start_local: "2024-05-18T12:28:19", site_id: 4 },
  ];
  assert.deepEqual(p.focusDives(target, pool).map((d) => d.id), [32, 33, 37]);
  const unplaced = { id: 78, start_local: "2026-08-14T08:34:00", site_id: null };
  assert.deepEqual(p.focusDives(unplaced, [
    { id: 79, start_local: "2026-08-14T10:20:46", site_id: null },
    { id: 78, start_local: "2026-08-14T08:34:00", site_id: null },
    { id: 70, start_local: "2026-08-13T10:00:00", site_id: null },
  ]).map((d) => d.id), [78, 79]);
});

test("focusDives: the dive itself is listed even when the pool lacks it", () => {
  const target = { id: 37, start_local: "2024-05-18T14:47:00", site_id: 4 };
  assert.deepEqual(p.focusDives(target, []), [target]);
  assert.deepEqual(p.focusDives(target, null), [target]);
});
