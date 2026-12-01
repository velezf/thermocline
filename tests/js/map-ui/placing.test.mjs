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

// --- "Use a site": existing sites ranked for the selected dives ---
const SITES = [
  { id: 1, name: "Molasses Reef" }, { id: 2, name: "Homestead Crater" },
  { id: 3, name: "Lake Allure" }, { id: 4, name: "Blue Hole" }, { id: 5, name: "Andros Wall" },
];
const DIVES = [ // 18 May 2024: #1 already moved to Lake Allure, #2-#6 still at Molasses
  { id: 32, start_local: "2024-05-18T12:28:19", site_id: 3 },
  { id: 33, start_local: "2024-05-18T12:47:11", site_id: 1 },
  { id: 34, start_local: "2024-05-18T14:08:08", site_id: 1 },
  { id: 37, start_local: "2024-05-18T14:47:00", site_id: 1 },
  { id: 50, start_local: "2024-05-20T10:00:00", site_id: 4 }, // two days later: same trip
  { id: 4, start_local: "2025-02-09T15:23:00", site_id: 2 }, // 9 Feb 2025: #16 at the crater
  { id: 3, start_local: "2025-02-09T14:30:00", site_id: null }, // #15 unplaced
];
const pick = (ids) => DIVES.filter((d) => ids.includes(d.id));
const names = (list) => list.map((s) => `${s.site.name}:${s.reason}`);

test("siteSuggestions: that day's other site first, then the trip, recent, then the rest by name", () => {
  const got = p.siteSuggestions({ targets: pick([33, 34, 37]), dives: DIVES, sites: SITES });
  assert.deepEqual(names(got), ["Lake Allure:day", "Blue Hole:trip", "Homestead Crater:recent", "Andros Wall:other"]);
  assert.equal(got[0].day, "2024-05-18");
});

test("siteSuggestions: an unplaced dive gets the site its day already uses", () => {
  const got = p.siteSuggestions({ targets: pick([3]), dives: DIVES, sites: SITES });
  assert.deepEqual(names(got).slice(0, 2), ["Homestead Crater:day", "Blue Hole:recent"]);
  assert.ok(names(got).includes("Molasses Reef:recent")); // no site to leave out: all offered
});

test("siteSuggestions: the shared current site is left out, mixed sites keep both, limit applies", () => {
  assert.ok(!names(p.siteSuggestions({ targets: pick([33, 34]), dives: DIVES, sites: SITES })).some((n) => n.startsWith("Molasses")));
  const mixed = names(p.siteSuggestions({ targets: pick([32, 33]), dives: DIVES, sites: SITES }));
  assert.ok(mixed.some((n) => n.startsWith("Molasses")) && mixed.some((n) => n.startsWith("Lake Allure")));
  assert.equal(p.siteSuggestions({ targets: pick([33]), dives: DIVES, sites: SITES, limit: 2 }).length, 2);
  assert.deepEqual(p.siteSuggestions({ targets: [], dives: DIVES, sites: SITES }), []);
});

test("parseFocusList: ?dives=a,b or ?dive=a, positive integers only, de-duplicated", () => {
  assert.deepEqual(p.parseFocusList("?dives=32,33,32"), [32, 33]);
  assert.deepEqual(p.parseFocusList("?dive=5"), [5]);
  for (const q of ["", "?dives=", "?dives=1,x", "?dives=0", "?dives=-2,3", "?dive=abc"]) assert.deepEqual(p.parseFocusList(q), [], q);
});

// --- "Find dive spots here": fetch POIs for the picker's view (POST /api/pois/fetch, ADR 0041) ---
test("findSpotsRequest: the view, rounded, when it is at most 4 degrees each way", () => {
  assert.deepEqual(p.findSpotsRequest([-81.4512345, 19.2512345, -81.0512345, 19.4012345]),
    { bbox: [-81.45123, 19.25123, -81.05123, 19.40123] });
  assert.deepEqual(p.findSpotsRequest([-82, 24, -78, 28]), { bbox: [-82, 24, -78, 28] });
});

test("findSpotsRequest: a wider view asks to zoom in (OpenStreetMap takes at most 4 degrees)", () => {
  assert.throws(() => p.findSpotsRequest([-83, 24, -78, 27]), /zoom in/i);
  assert.throws(() => p.findSpotsRequest([-180, -60, 180, 60]), /zoom in/i);
});

test("findSpotsSummary: what each source found, biggest first, and which did not answer", () => {
  assert.equal(
    p.findSpotsSummary({ fetched: { osm: 9, noaa: 0, wikidata: 1, thediveapi: 200 }, errors: {} }),
    "Found 210 dive spots, wrecks and shops here: TheDiveAPI 200, OpenStreetMap 9, Wikidata 1.");
  assert.equal(
    p.findSpotsSummary({ fetched: { osm: 9 }, errors: { noaa: "timeout", thediveapi: "HTTP 429" } }),
    "Found 9 dive spots, wrecks and shops here: OpenStreetMap 9. NOAA charts and TheDiveAPI did not answer.");
  assert.equal(p.findSpotsSummary({ fetched: { osm: 0, noaa: 0 } }), "No dive spots found here.");
});

test("findSpotsSummary: TheDiveAPI's requests left, a press that was cut short, a used-up day", () => {
  assert.equal(
    p.findSpotsSummary({ fetched: { thediveapi: 91 }, notes: { thediveapi: { remaining: 17, limit: 20, capped: false } } }),
    "Found 91 dive spots, wrecks and shops here: TheDiveAPI 91. TheDiveAPI: 17 of 20 free requests left today.");
  assert.equal(
    p.findSpotsSummary({ fetched: { thediveapi: 1000 }, notes: { thediveapi: { remaining: 12, limit: 20, capped: true } } }),
    "Found 1000 dive spots, wrecks and shops here: TheDiveAPI 1000. TheDiveAPI has more sites here than one press brings: zoom in and press again for the rest. TheDiveAPI: 12 of 20 free requests left today.");
  assert.equal(
    p.findSpotsSummary({ fetched: { osm: 9 }, errors: { thediveapi: "thediveapi: today's free requests are used up (HTTP 429)" } }),
    "Found 9 dive spots, wrecks and shops here: OpenStreetMap 9. TheDiveAPI's free requests for today are used up; the others still ran.");
});

test("findSpotsTone: ok, a warning for trouble or few requests left, an error when nothing came back", () => {
  assert.equal(p.findSpotsTone({ fetched: { osm: 3, thediveapi: 5 }, notes: { thediveapi: { remaining: 15, limit: 20 } } }), "ok");
  assert.equal(p.findSpotsTone({ fetched: { osm: 3 }, errors: { noaa: "timeout" } }), "warn");
  assert.equal(p.findSpotsTone({ fetched: { thediveapi: 5 }, notes: { thediveapi: { remaining: 2, limit: 20 } } }), "warn");
  assert.equal(p.findSpotsTone({ fetched: { thediveapi: 5 }, notes: { thediveapi: { remaining: 9, capped: true } } }), "warn");
  assert.equal(p.findSpotsTone({ fetched: {}, errors: { osm: "busy" } }), "error");
});

test("findSpotsSummary: World Dive Centres counts its shops and its monthly requests", () => {
  assert.equal(
    p.findSpotsSummary({ fetched: { thediveapi: 7, divecentres: 32 },
      notes: { thediveapi: { remaining: 14, limit: 20, capped: false, period: "day" },
        divecentres: { remaining: 18, limit: 20, capped: false, period: "month" } } }),
    "Found 39 dive spots, wrecks and shops here: World Dive Centres 32, TheDiveAPI 7. TheDiveAPI: 14 of 20 free requests left today. World Dive Centres: 18 of 20 free requests left this month.");
  assert.equal(
    p.findSpotsSummary({ fetched: { divecentres: 200 }, notes: { divecentres: { remaining: 9, limit: 20, capped: true, period: "month" } } }),
    "Found 200 dive spots, wrecks and shops here: World Dive Centres 200. World Dive Centres has more shops here than one press brings: zoom in and press again for the rest. World Dive Centres: 9 of 20 free requests left this month.");
  assert.equal(
    p.findSpotsSummary({ fetched: { osm: 4 }, errors: { divecentres: "divecentres: free requests are used up (HTTP 429)" } }),
    "Found 4 dive spots, wrecks and shops here: OpenStreetMap 4. World Dive Centres' free requests for this month are used up; the others still ran.");
  assert.equal(p.findSpotsTone({ fetched: { divecentres: 3 }, notes: { divecentres: { remaining: 2, limit: 20 } } }), "warn");
});

// Seen live: a press in the Keys stored 26 dive spots, but Places had Dive spots and Wrecks
// switched off, so none were drawn and the toast didn't say why.
test("hiddenKindsNote: says which fetched kinds are switched off under Places", () => {
  assert.equal(p.hiddenKindsNote(["divespot", "wreck", "dive_shop"]), null);
  assert.equal(p.hiddenKindsNote(["divespot", "wreck", "dive_shop", "obstruction"]), null);
  assert.equal(p.hiddenKindsNote(["dive_shop", "obstruction"]),
    "Dive spots and Wrecks are switched off under Places, so some of these aren't drawn.");
  assert.equal(p.hiddenKindsNote(["divespot", "wreck"]),
    "Dive shops are switched off under Places, so some of these aren't drawn.");
});
