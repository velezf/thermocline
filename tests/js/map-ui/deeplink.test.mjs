import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const { parseDeepLink } = await import(MAP + "deeplink.js");

test("parseDeepLink reads ?site=&lat=&lon= from the logbook sheet's map link", () => {
  assert.deepEqual(parseDeepLink("?site=7&lat=25.01&lon=-80.375"),
    { siteId: 7, center: [-80.375, 25.01], zoom: 12 });
});

test("parseDeepLink works with only a site, or only coordinates", () => {
  assert.deepEqual(parseDeepLink("?site=7"), { siteId: 7, center: null, zoom: 12 });
  assert.deepEqual(parseDeepLink("?lat=-8.5&lon=115.25"), { siteId: null, center: [115.25, -8.5], zoom: 12 });
});

test("parseDeepLink ignores junk and out-of-range values", () => {
  assert.equal(parseDeepLink(""), null);
  assert.equal(parseDeepLink("?foo=1"), null);
  assert.equal(parseDeepLink("?site=abc"), null);
  assert.deepEqual(parseDeepLink("?site=3&lat=95&lon=0"), { siteId: 3, center: null, zoom: 12 });
  assert.deepEqual(parseDeepLink("?site=3&lat=1&lon="), { siteId: 3, center: null, zoom: 12 });
  assert.equal(parseDeepLink("?site=-2&lat=x&lon=y"), null);
});

// --- Open in Windy (https://www.windy.com/?[overlay,]lat,lon,zoom; checked live 2026-12-01) ---
test("windyUrl opens Windy at the same place, one zoom level up, with an optional overlay", async () => {
  const d = await import(MAP + "deeplink.js");
  assert.equal(d.windyUrl({ lat: 19.31234, lon: -81.39876, zoom: 8.4 }), "https://www.windy.com/?19.312,-81.399,9");
  assert.equal(d.windyUrl({ lat: 19.3, lon: -81.4, zoom: 8 }, "currents"), "https://www.windy.com/?currents,19.300,-81.400,9");
  assert.equal(d.windyUrl({ lat: 0, lon: 190, zoom: 0 }), "https://www.windy.com/?0.000,-170.000,3");
});

test("windyOverlay follows what is on: wind particles, then currents, then sea temperature", async () => {
  const d = await import(MAP + "deeplink.js");
  assert.equal(d.windyOverlay(["wind_particles", "currents", "sst"]), null);
  assert.equal(d.windyOverlay(["currents_arrows", "sst"]), "currents");
  assert.equal(d.windyOverlay(["current_particles"]), "currents");
  assert.equal(d.windyOverlay(["sst_anomaly"]), "sst");
  assert.equal(d.windyOverlay(["sst_model"]), "sst");
  assert.equal(d.windyOverlay([]), null);
});
