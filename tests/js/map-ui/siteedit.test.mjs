import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const e = await import(MAP + "siteedit.js");

const SITE = { id: 4, name: "Molasses Reef", lat: 25.009859, lon: -80.375542, kind: "reef", wishlist: 0, notes: "" };
const form = (over = {}) => ({ name: SITE.name, kind: SITE.kind, wishlist: false, notes: "", lat: SITE.lat, lon: SITE.lon, ...over });

test("siteChanges: only what changed, trimmed, wishlist as a boolean", () => {
  assert.deepEqual(e.siteChanges(SITE, form()), { ok: true, patch: {} });
  assert.deepEqual(e.siteChanges(SITE, form({ name: "  Dutch Springs ", kind: "quarry", wishlist: true, notes: "cold" })),
    { ok: true, patch: { name: "Dutch Springs", kind: "quarry", wishlist: true, notes: "cold" } });
});

test("siteChanges: a spring is a site kind (Blue Grotto, Homestead Crater)", () => {
  assert.deepEqual(e.siteChanges(SITE, form({ kind: "spring" })), { ok: true, patch: { kind: "spring" } });
});

test("siteChanges: a moved pin sends lat/lon rounded to 6 decimals; an unmoved one sends neither", () => {
  assert.deepEqual(e.siteChanges(SITE, form({ lat: 40.70000049, lon: -75.3 })).patch, { lat: 40.7, lon: -75.3 });
  assert.deepEqual(e.siteChanges(SITE, form({ lat: SITE.lat + 1e-9 })).patch, {});
});

test("siteChanges: refuses an empty name, an unknown kind or an off-map position", () => {
  assert.deepEqual(e.siteChanges(SITE, form({ name: "   " })), { ok: false, error: "Give the site a name" });
  assert.equal(e.siteChanges(SITE, form({ kind: "cave" })).ok, false);
  assert.equal(e.siteChanges(SITE, form({ lat: 95 })).ok, false);
});

test("deleteQuestion says what happens to the dives", () => {
  assert.equal(e.deleteQuestion("Molasses Reef", 6), "Delete Molasses Reef? Its 6 dives go back to the inbox to be placed again.");
  assert.equal(e.deleteQuestion("Spot", 1), "Delete Spot? Its 1 dive goes back to the inbox to be placed again.");
  assert.equal(e.deleteQuestion("Wish", 0), "Delete Wish? No dives use it.");
});

test("newSiteBody: a POST /api/sites body, wishlist by default", () => {
  assert.deepEqual(e.newSiteBody({ name: " Blue Hole ", lat: 17.31560049, lon: -87.5347, kind: "wall" }),
    { name: "Blue Hole", lat: 17.3156, lon: -87.5347, kind: "wall", wishlist: true });
  assert.equal(e.newSiteBody({ name: "x", lat: 1, lon: 2, kind: "reef", wishlist: false }).wishlist, false);
  assert.throws(() => e.newSiteBody({ name: "", lat: 1, lon: 2 }), /name/);
});

test("siteChanges: area and country, trimmed, only when changed", () => {
  const site = { ...SITE, area: "Key Largo", country: "United States" };
  assert.deepEqual(e.siteChanges(site, form({ area: "Key Largo", country: "United States" })).patch, {});
  assert.deepEqual(e.siteChanges(site, form({ area: " Upper Keys ", country: "United States" })).patch, { area: "Upper Keys" });
  assert.deepEqual(e.siteChanges(SITE, form({ area: "", country: " USA " })).patch, { country: "USA" });
});

test("newSiteBody: kept private on request, else shared by the server's default (ADR 0055)", () => {
  assert.equal(e.newSiteBody({ name: "Quarry", lat: 1, lon: 2, keepPrivate: true }).visibility, "private");
  assert.equal("visibility" in e.newSiteBody({ name: "Reef", lat: 1, lon: 2 }), false);
});

test("siteChanges: on a site you may not change, only your wishlist and notes (ADR 0055)", () => {
  const theirs = { ...SITE, editable: false };
  assert.deepEqual(e.siteChanges(theirs, form({ wishlist: true, notes: "dawn" })),
    { ok: true, patch: { wishlist: true, notes: "dawn" } });
  for (const change of [{ name: "Renamed" }, { kind: "wreck" }, { lat: 26 }]) {
    const r = e.siteChanges(theirs, form(change));
    assert.equal(r.ok, false, JSON.stringify(change));
    assert.match(r.error, /added this shared site/);
  }
});
