import { test } from "node:test";
import assert from "node:assert/strict";
import { areaRequest } from "../../../src/thermocline/static/js/logbook/areas.js";

const AREAS = [{ area: "Bonaire", country: "Netherlands" }, { area: "Key Largo", country: "United States" }];

test("areaRequest: an existing area (any case) keeps its spelling and brings its country", () => {
  assert.deepEqual(areaRequest({ area: " key largo " }, [3, 5], AREAS),
    { site_ids: [3, 5], area: "Key Largo", country: "United States" });
});

test("areaRequest: a new area is sent as typed, and each site keeps its country", () => {
  assert.deepEqual(areaRequest({ area: " Islamorada " }, [7], AREAS), { site_ids: [7], area: "Islamorada" });
});

test("areaRequest: it needs a name and at least one site", () => {
  assert.throws(() => areaRequest({ area: "  " }, [1], AREAS), /name/i);
  assert.throws(() => areaRequest({ area: "Bonaire" }, [], AREAS), /site/i);
});

// --- Edit a selected site on the sites page ---
import * as areas from "../../../src/thermocline/static/js/logbook/areas.js";

const SITE = {
  id: 4, name: "Salt Pier", kind: "other", area: "", country: "", wishlist: false, notes: "",
  lat: 12.083321, lon: -68.283311,
};
const form = (over = {}) => ({ name: SITE.name, kind: SITE.kind, area: "", country: "", wishlist: false, notes: "", ...over });

test("siteToEdit: Edit works on exactly one selected site", () => {
  assert.equal(areas.siteToEdit([4], [SITE]), SITE);
  assert.equal(areas.siteToEdit([], [SITE]), null);
  assert.equal(areas.siteToEdit([4, 5], [SITE, { ...SITE, id: 5 }]), null);
  assert.equal(areas.siteToEdit([9], [SITE]), null);
});

test("siteEditRequest: only the changed fields, and never the position", () => {
  assert.deepEqual(areas.siteEditRequest(SITE, form(), AREAS), { ok: true, patch: {} });
  assert.deepEqual(
    areas.siteEditRequest(SITE, form({ name: " Salt Pier North ", kind: "shore", wishlist: true, notes: "Tugboat nearby" }), AREAS),
    { ok: true, patch: { name: "Salt Pier North", kind: "shore", wishlist: true, notes: "Tugboat nearby" } },
  );
});

test("siteEditRequest: a known area (any case) keeps its spelling and brings its country", () => {
  assert.deepEqual(areas.siteEditRequest(SITE, form({ area: " bonaire " }), AREAS),
    { ok: true, patch: { area: "Bonaire", country: "Netherlands" } });
  // a country typed by hand wins
  assert.deepEqual(areas.siteEditRequest(SITE, form({ area: "bonaire", country: "Caribbean Netherlands" }), AREAS),
    { ok: true, patch: { area: "Bonaire", country: "Caribbean Netherlands" } });
  // a new area is sent as typed
  assert.deepEqual(areas.siteEditRequest(SITE, form({ area: "Kralendijk" }), AREAS),
    { ok: true, patch: { area: "Kralendijk" } });
});

test("siteEditRequest: a site needs a name and one of the site kinds", () => {
  assert.match(areas.siteEditRequest(SITE, form({ name: "  " }), AREAS).error, /name/i);
  assert.equal(areas.siteEditRequest(SITE, form({ kind: "cave" }), AREAS).ok, false);
});

test("siteEditRequest: on a shared site someone else added, only wishlist and notes (ADR 0055)", () => {
  const theirs = { id: 3, name: "Salt Pier", kind: "shore", area: "Bonaire", country: "Bonaire", notes: "", wishlist: false, lat: 12.08, lon: -68.28, editable: false };
  const same = { name: "Salt Pier", kind: "shore", area: "Bonaire", country: "Bonaire" };
  assert.deepEqual(areas.siteEditRequest(theirs, { ...same, notes: "dawn", wishlist: true }, []),
    { ok: true, patch: { wishlist: true, notes: "dawn" } });
  assert.equal(areas.siteEditRequest(theirs, { ...same, name: "Renamed", notes: "", wishlist: false }, []).ok, false);
});
