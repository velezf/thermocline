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
