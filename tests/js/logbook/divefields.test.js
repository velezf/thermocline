import { test } from "node:test";
import assert from "node:assert/strict";
import { changes, coreBody, coreForm, newDiveBody, parseTemp } from "../../../src/thermocline/static/js/logbook/divefields.js";

const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} is not ${b}`);

const IMPERIAL_FORM = {
  date: "2019-07-04", time: "09:15", dive_number: "12", duration_min: "45",
  max_depth: "60", avg_depth: "35", min_temp: "80", max_temp: "82",
  dive_mode: "oc", o2: "32", he: "",
};

test("core fields typed in imperial units become SI for the API", () => {
  const body = coreBody(IMPERIAL_FORM, "imperial");
  assert.equal(body.start_local, "2019-07-04T09:15");
  assert.equal(body.dive_number, 12);
  assert.equal(body.duration_s, 2700);
  near(body.max_depth_m, 18.288);
  near(body.avg_depth_m, 10.668);
  near(body.min_temp_c, 26.6667, 1e-3);
  near(body.max_temp_c, 27.7778, 1e-3);
  assert.equal(body.dive_mode, "oc");
  assert.deepEqual(body.gases, [{ o2: 0.32, he: 0 }]);
});

test("metric values pass through; fractional minutes become whole seconds", () => {
  const body = coreBody({ ...IMPERIAL_FORM, duration_min: "45.5", max_depth: "18,3", avg_depth: "9.5", min_temp: "26.5", max_temp: "28", o2: "21", he: "35" }, "metric");
  assert.equal(body.duration_s, 2730);
  near(body.max_depth_m, 18.3);
  near(body.avg_depth_m, 9.5);
  near(body.min_temp_c, 26.5);
  assert.deepEqual(body.gases, [{ o2: 0.21, he: 0.35 }]);
});

test("blank optional core fields are null, and no gas is an empty list", () => {
  const body = coreBody({ date: "2019-07-04", time: "09:15", duration_min: "45", max_depth: "60" }, "imperial");
  assert.equal(body.dive_number, null);
  assert.equal(body.avg_depth_m, null);
  assert.equal(body.min_temp_c, null);
  assert.equal(body.max_temp_c, null);
  assert.equal(body.dive_mode, null);
  assert.deepEqual(body.gases, []);
});

test("temperatures may be below freezing", () => {
  near(parseTemp("-1.5", "metric").value, -1.5);
  near(parseTemp("28", "imperial").value, -2.2222, 1e-3);
  assert.equal(parseTemp(" ", "metric").value, null);
  assert.ok(parseTemp("warm", "metric").error);
});

test("bad core input throws a message naming the field", () => {
  const cases = [
    [{ date: "" }, /date/i],
    [{ time: "" }, /time/i],
    [{ duration_min: "" }, /bottom time/i],
    [{ duration_min: "0" }, /bottom time/i],
    [{ duration_min: "abc" }, /bottom time/i],
    [{ max_depth: "" }, /max depth/i],
    [{ max_depth: "-3" }, /max depth/i],
    [{ avg_depth: "deep" }, /avg depth/i],
    [{ min_temp: "warm" }, /temp/i],
    [{ o2: "150" }, /o₂|o2|oxygen/i],
    [{ o2: "0" }, /o₂|o2|oxygen/i],
    [{ o2: "", he: "30" }, /o₂|o2|oxygen/i],
    [{ o2: "32", he: "80" }, /100/],
    [{ dive_number: "2.5" }, /dive number/i],
    [{ dive_number: "0" }, /dive number/i],
  ];
  for (const [change, message] of cases) {
    assert.throws(() => coreBody({ ...IMPERIAL_FORM, ...change }, "imperial"), message, JSON.stringify(change));
  }
});

test("a stored dive fills the edit form in display units and comes back unchanged", () => {
  const dive = {
    start_local: "2019-07-04T09:15:00", dive_number: 12, duration_s: 2700,
    max_depth_m: 18.288, avg_depth_m: 10.668, min_temp_c: 26.6667, max_temp_c: null,
    dive_mode: "oc", gases: [{ o2: 0.32, he: 0 }],
  };
  const form = coreForm(dive, "imperial");
  assert.deepEqual(form, {
    date: "2019-07-04", time: "09:15", dive_number: "12", duration_min: "45",
    max_depth: "60", avg_depth: "35", min_temp: "80", max_temp: "",
    dive_mode: "oc", o2: "32", he: "",
  });
  const metric = coreForm({ ...dive, dive_number: null, dive_mode: null, gases: [] }, "metric");
  assert.equal(metric.max_depth, "18.3");
  assert.equal(metric.min_temp, "26.7");
  assert.equal(metric.dive_number, "");
  assert.equal(metric.dive_mode, "");
  assert.equal(metric.o2, "");
  assert.equal(coreForm({ ...dive, gases: [{ o2: 0.18, he: 0.45 }] }, "metric").he, "45");
});

test("changes keeps only what differs, comparing gases by value", () => {
  const before = coreBody(IMPERIAL_FORM, "imperial");
  assert.deepEqual(changes(before, coreBody(IMPERIAL_FORM, "imperial")), {});
  const after = coreBody({ ...IMPERIAL_FORM, max_depth: "65", o2: "", time: "10:00" }, "imperial");
  const diff = changes(before, after);
  assert.deepEqual(Object.keys(diff).sort(), ["gases", "max_depth_m", "start_local"]);
  assert.deepEqual(diff.gases, []);
  assert.equal(diff.start_local, "2019-07-04T10:00");
});

test("the new-dive form adds the site and the logbook fields people filled in", () => {
  const body = newDiveBody({
    ...IMPERIAL_FORM, site_id: "4", title: "  Rental computer ", buddy: "Sam", divemaster: "",
    tank: "AL80", start_pressure: "3000", end_pressure: "700", weight: "10", suit: "",
    entry: "shore", visibility: "50", rating: "4", tags: "night, macro,, night", journal: "Seahorses.",
  }, "imperial");
  assert.equal(body.site_id, 4);
  assert.equal(body.duration_s, 2700);
  assert.equal(body.title, "Rental computer");
  assert.equal(body.buddy, "Sam");
  assert.equal(body.tank, "AL80");
  assert.equal(body.entry, "shore");
  assert.equal(body.journal, "Seahorses.");
  assert.equal(body.tags, "night, macro");
  assert.ok(!("divemaster" in body) && !("suit" in body));
  near(body.start_pressure_bar, 206.843, 1e-2);
  near(body.end_pressure_bar, 48.263, 1e-2);
  near(body.weight_kg, 4.5359, 1e-3);
  near(body.visibility_m, 15.24, 1e-6);
  assert.equal(body.rating, 4);
});

test("the new-dive form leaves out a blank site, rating and numbers", () => {
  const body = newDiveBody({ ...IMPERIAL_FORM, site_id: "", rating: "", weight: "", visibility: "" }, "metric");
  assert.equal(body.site_id, null);
  for (const key of ["rating", "weight_kg", "visibility_m", "start_pressure_bar", "end_pressure_bar"]) {
    assert.ok(!(key in body), key);
  }
});

test("bad logbook numbers in the new-dive form throw", () => {
  assert.throws(() => newDiveBody({ ...IMPERIAL_FORM, weight: "-1" }, "imperial"), /weight/i);
  assert.throws(() => newDiveBody({ ...IMPERIAL_FORM, start_pressure: "lots" }, "imperial"), /pressure/i);
  assert.throws(() => newDiveBody({ ...IMPERIAL_FORM, rating: "7" }, "imperial"), /rating/i);
});
