import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const f = await import(MAP + "format.js");

const dive = { id: 7, dive_number: 12, start_local: "2025-06-14T09:05:00", duration_s: 2400,
  max_depth_m: 18.3, min_temp_c: 27.2, site_id: null, site_name: null, lat: null, lon: null };

test("diveTitle uses the dive number when there is one", () => {
  assert.equal(f.diveTitle(dive), "Dive #12");
  assert.equal(f.diveTitle({ ...dive, dive_number: null }), "Dive");
});

test("diveStats formats depth, time and temperature in the chosen units", () => {
  assert.equal(f.diveStats(dive, "metric"), "18 m · 40:00 · 27 °C");
  assert.equal(f.diveStats(dive, "imperial"), "60 ft · 40:00 · 81 °F");
});

test("diveStats leaves out values the dive does not have", () => {
  assert.equal(f.diveStats({ ...dive, min_temp_c: null, duration_s: null }, "metric"), "18 m");
});

test("distanceLabel switches to km past 1000 m", () => {
  assert.equal(f.distanceLabel(84.6), "85 m");
  assert.equal(f.distanceLabel(1234), "1.2 km");
  assert.equal(f.distanceLabel(null), "");
});

test("POI kinds have labels and a theme colour variable", () => {
  for (const kind of ["wreck", "divespot", "dive_shop", "obstruction"]) {
    assert.ok(f.POI_KINDS[kind].label, kind);
    assert.match(f.POI_KINDS[kind].color, /^--[a-z]+$/);
  }
  assert.equal(f.poiKindLabel("wreck"), "Wreck");
  assert.equal(f.poiKindLabel("mystery"), "Place");
});

test("poiKindToSiteKind maps POI kinds onto site kinds from schema.sql", () => {
  assert.equal(f.poiKindToSiteKind("wreck"), "wreck");
  assert.equal(f.poiKindToSiteKind("obstruction"), "wreck");
  assert.equal(f.poiKindToSiteKind("divespot"), "other");
  assert.equal(f.poiKindToSiteKind(undefined), "other");
  for (const k of ["wreck", "divespot", "dive_shop", "obstruction", "x"]) {
    assert.ok(f.SITE_KINDS.includes(f.poiKindToSiteKind(k)));
  }
});

test("knots formats AIS speed, which is already in knots", () => {
  assert.equal(f.knots(12.34), "12.3 kn");
  assert.equal(f.knots(null), "—");
});

test("coords renders lat/lon with hemispheres", () => {
  assert.equal(f.coords(25.12346, -80.4), "25.1235° N, 80.4000° W");
  assert.equal(f.coords(-8.5, 115.25), "8.5000° S, 115.2500° E");
});

test("poiCanBeASite: dive spots and wrecks can go on your wishlist; dive shops can't", () => {
  assert.equal(f.poiCanBeASite("divespot"), true);
  assert.equal(f.poiCanBeASite("wreck"), true);
  assert.equal(f.poiCanBeASite("dive_shop"), false);
});
