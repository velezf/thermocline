import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const s = await import(MAP + "search.js");

const sites = [
  { id: 1, name: "Molasses Reef", lat: 25.01, lon: -80.37, kind: "reef", poi_id: 50 },
  { id: 2, name: "Blue Heron Bridge", lat: 26.78, lon: -80.04, kind: "shore", poi_id: null },
  { id: 3, name: "Spiegel Grove", lat: 25.06, lon: -80.31, kind: "wreck", poi_id: null },
  { id: 4, name: "Reef of Blues", lat: 1, lon: 1, kind: "reef", poi_id: null },
];

test("matchSites is case-insensitive and ranks prefix matches first", () => {
  assert.deepEqual(s.matchSites(sites, "blue").map((x) => x.id), [2, 4]);
  assert.deepEqual(s.matchSites(sites, "  REEF ").map((x) => x.id), [4, 1]);
  assert.deepEqual(s.matchSites(sites, "").map((x) => x.id), []);
});

test("isSearchable needs at least two characters", () => {
  assert.equal(s.isSearchable(" a "), false);
  assert.equal(s.isSearchable("ab"), true);
  assert.equal(s.isSearchable(null), false);
});

test("groupSearchResults orders groups sites, pois, places and drops empty groups", () => {
  const pois = { type: "FeatureCollection", features: [
    { type: "Feature", geometry: { type: "Point", coordinates: [-80.37, 25.01] },
      properties: { id: 50, kind: "divespot", name: "Molasses Reef", depth_m: 9 } },
    { type: "Feature", geometry: { type: "Point", coordinates: [-80.3, 25.0] },
      properties: { id: 51, kind: "wreck", name: "Benwood", depth_m: 15 } },
  ] };
  const places = [{ name: "Key Largo, Monroe County, Florida, United States", lat: 25.08,
    lon: -80.44, bbox: [-80.5, 25.0, -80.3, 25.2] }];
  const groups = s.groupSearchResults({ sites, pois, places }, "e");
  assert.deepEqual(groups.map((g) => g.key), ["sites", "pois", "places"]);
  // POI 50 is already the site "Molasses Reef", so it is not offered twice.
  assert.deepEqual(groups[1].items.map((i) => i.id), [51]);
  assert.deepEqual(groups[1].items[0], { type: "poi", id: 51, name: "Benwood", lat: 25.0,
    lon: -80.3, kind: "wreck", sub: "Wreck · 15 m", depth_m: 15, feature: pois.features[1] });
  assert.equal(groups[2].items[0].name, "Key Largo");
  assert.equal(groups[2].items[0].sub, "Monroe County, Florida, United States");
  assert.deepEqual(groups[2].items[0].bbox, [-80.5, 25.0, -80.3, 25.2]);
});

test("groupSearchResults tolerates missing sources (endpoint down)", () => {
  const groups = s.groupSearchResults({ sites: null, pois: null, places: null }, "blue");
  assert.deepEqual(groups, []);
  const only = s.groupSearchResults({ sites, pois: undefined, places: [] }, "spieg");
  assert.deepEqual(only.map((g) => g.key), ["sites"]);
  assert.equal(only[0].items[0].type, "site");
});

test("firstResult picks the first item across groups", () => {
  assert.equal(s.firstResult([]), null);
  const groups = s.groupSearchResults({ sites, pois: null, places: null }, "spieg");
  assert.equal(s.firstResult(groups).id, 3);
});

// Nominatim's usage policy forbids client-side auto-complete: place search runs only on an
// explicit Enter, never while typing (ADR 0008). Sites and POIs are local, so they stay live.
test("planSearch: typing searches local sources only", () => {
  assert.deepEqual(s.planSearch({ trigger: "input", q: "spiegel", lastPlaceQuery: null }),
    { local: true, places: false });
});

test("planSearch: Enter on a new query searches places", () => {
  assert.deepEqual(s.planSearch({ trigger: "enter", q: "Key Largo", lastPlaceQuery: null }),
    { local: true, places: true });
});

test("planSearch: Enter again on the same query picks a result instead", () => {
  assert.deepEqual(s.planSearch({ trigger: "enter", q: " key largo ", lastPlaceQuery: "Key Largo" }),
    { local: false, places: false });
});

test("planSearch: too-short queries search nothing", () => {
  assert.deepEqual(s.planSearch({ trigger: "enter", q: "k", lastPlaceQuery: null }),
    { local: false, places: false });
});

test("matchSites also finds sites by area or country, after name matches", () => {
  const list = [
    { id: 1, name: "Salt Pier", area: "Bonaire", country: "Netherlands" },
    { id: 2, name: "Bonaire Wall", area: "", country: "" },
    { id: 3, name: "Molasses Reef", area: "Key Largo", country: "United States" },
    { id: 4, name: "1000 Steps", area: "bonaire", country: "Netherlands" },
  ];
  assert.deepEqual(s.matchSites(list, "bonaire").map((x) => x.id), [2, 4, 1]);
  assert.deepEqual(s.matchSites(list, "united").map((x) => x.id), [3]);
});

test("a site search result names its area", () => {
  const list = [{ id: 1, name: "Salt Pier", lat: 12.08, lon: -68.28, kind: "shore", area: "Bonaire", country: "Netherlands" }];
  const [group] = s.groupSearchResults({ sites: list, pois: null, places: null }, "salt");
  assert.equal(group.items[0].sub, "Your site · Bonaire");
  const loose = [{ id: 2, name: "Lake Allure", lat: 39.9, lon: -76.2, kind: "quarry", area: "", country: "United States" }];
  assert.equal(s.groupSearchResults({ sites: loose, pois: null, places: null }, "lake")[0].items[0].sub, "Your site · United States");
});
