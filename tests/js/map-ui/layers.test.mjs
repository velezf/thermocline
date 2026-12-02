import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const L = await import(MAP + "layers.js");

const sst = { id: "sst", name: "Sea surface temperature", group: "Temperature", type: "raster",
  tiles: ["https://example.test/sst/{z}/{y}/{x}.png"], tileSize: 256, minzoom: 0, maxzoom: 7,
  attribution: "NASA GIBS", opacity: 0.7, time: "daily", date: "2025-06-14",
  legend: { unit: "°C", min: 20, max: 32, colors: ["#00f", "#0f0", "#f00"] }, default_on: true };
const chl = { ...sst, id: "chl", name: "Chlorophyll", group: "Water", legend: null,
  default_on: false, opacity: null, tileSize: undefined };

test("groupLayers keeps first-seen group order", () => {
  const groups = L.groupLayers([sst, chl, { ...sst, id: "sst2" }]);
  assert.deepEqual(groups.map((g) => [g.group, g.layers.map((l) => l.id)]),
    [["Temperature", ["sst", "sst2"]], ["Water", ["chl"]]]);
  assert.deepEqual(L.groupLayers(null), []);
});

test("sourceSpec builds a raster source, defaulting tileSize to 256", () => {
  assert.deepEqual(L.sourceSpec(sst), { type: "raster", tiles: sst.tiles, tileSize: 256,
    minzoom: 0, maxzoom: 7, attribution: "NASA GIBS" });
  assert.equal(L.sourceSpec(chl).tileSize, 256);
});

test("layerSpec ids are namespaced and carry opacity and visibility", () => {
  assert.deepEqual(L.layerSpec(sst, { on: false, opacity: 0.4 }), {
    id: "ocean-sst", type: "raster", source: "ocean-sst",
    layout: { visibility: "none" }, paint: { "raster-opacity": 0.4 } });
  assert.equal(L.layerId("x"), "ocean-x");
});

test("reconcileState keeps the user's choices and defaults new layers", () => {
  const prev = { sst: { on: false, opacity: 0.3 } };
  assert.deepEqual(L.reconcileState(prev, [sst, chl]), {
    sst: { on: false, opacity: 0.3 },
    chl: { on: false, opacity: 0.8 },
  });
  assert.deepEqual(L.reconcileState({}, [sst]), { sst: { on: true, opacity: 0.7 } });
});

test("legendGradient spreads colours evenly; null without a legend", () => {
  assert.equal(L.legendGradient(sst.legend), "linear-gradient(90deg, #00f 0%, #0f0 50%, #f00 100%)");
  assert.equal(L.legendGradient(null), null);
  assert.equal(L.legendGradient({ colors: ["#abc"] }), "linear-gradient(90deg, #abc 0%, #abc 100%)");
});

test("legendLabels formats min/max with the unit", () => {
  assert.deepEqual(L.legendLabels(sst.legend), { min: "20", max: "32 °C" });
  assert.deepEqual(L.legendLabels({ unit: "mg/m³", min: 0.01, max: 10, colors: [] }),
    { min: "0.01", max: "10 mg/m³" });
});

test("anyTimed is true when some layer changes with the date", () => {
  assert.equal(L.anyTimed([sst]), true);
  assert.equal(L.anyTimed([{ ...sst, time: null }]), false);
  assert.equal(L.anyTimed([]), false);
});

test("legendLabels shows temperatures in °F for imperial units; a change in temperature is only scaled", () => {
  const sst = { unit: "°C", quantity: "temperature", min: 0, max: 32, colors: [] };
  const anomaly = { unit: "°C", quantity: "temperature_change", min: -3, max: 3, colors: [] };
  assert.deepEqual(L.legendLabels(sst, "imperial"), { min: "32", max: "90 °F" });
  assert.deepEqual(L.legendLabels(anomaly, "imperial"), { min: "-5.4", max: "5.4 °F" });
  assert.deepEqual(L.legendLabels(sst, "metric"), { min: "0", max: "32 °C" });
  assert.deepEqual(L.legendLabels({ unit: "mg/m³", min: 0.01, max: 20, colors: [] }, "imperial"), { min: "0.01", max: "20 mg/m³" });
});

test("legendLabels: current speeds are always knots (as on the dive sheet); wind is knots for imperial", () => {
  const current = { unit: "m/s", quantity: "current_speed", min: 0, max: 2, colors: [] };
  const wind = { unit: "m/s", quantity: "wind_speed", min: 0, max: 20, colors: [] };
  assert.deepEqual(L.legendLabels(current, "imperial"), { min: "0", max: "3.9 kn" });
  assert.deepEqual(L.legendLabels(current, "metric"), { min: "0", max: "3.9 kn" });
  assert.deepEqual(L.legendLabels(wind, "imperial"), { min: "0", max: "39 kn" });
  assert.deepEqual(L.legendLabels(wind, "metric"), { min: "0", max: "20 m/s" });
});

test("layerStamp: hourly layers show their hour, daily ones their date", () => {
  assert.equal(L.layerStamp({ date: "2026-12-01", valid: "2026-12-01T22:00:00Z" }), "1 Dec 22:00 UTC");
  assert.equal(L.layerStamp({ date: "2026-11-29", valid: null }), "2026-11-29");
  assert.equal(L.layerStamp({ date: null }), null);
});

test("legendLabels: a Celsius range with a fraction (68-90 F) reads as whole F, and C to a tenth", () => {
  const sst = { unit: "°C", quantity: "temperature", min: 20, max: 32.2222, colors: [] };
  assert.deepEqual(L.legendLabels(sst, "imperial"), { min: "68", max: "90 °F" });
  assert.deepEqual(L.legendLabels(sst, "metric"), { min: "20", max: "32.2 °C" });
});
