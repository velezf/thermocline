import { test } from "node:test";
import assert from "node:assert/strict";
import { COURSES, SPECIALTIES } from "../../../src/thermocline/static/js/logbook/padi.js";
import { hasTag, splitTags, tagSuggestions, toggleTag } from "../../../src/thermocline/static/js/logbook/tags.js";

const lower = (xs) => xs.map((x) => x.toLowerCase());

test("PADI specialties: the two required Advanced Open Water dives are there, tags are distinct", () => {
  const tags = SPECIALTIES.map((s) => s.tag);
  assert.ok(tags.includes("Deep") && tags.includes("Navigation"));
  assert.ok(tags.includes("Night") && tags.includes("Drift"));
  assert.equal(new Set(lower(tags)).size, tags.length);
  for (const s of SPECIALTIES) assert.ok(s.tag && s.course, JSON.stringify(s));
});

test("PADI courses: core courses and every specialty course, no repeats", () => {
  assert.ok(COURSES.includes("Open Water Diver"));
  assert.ok(COURSES.includes("Advanced Open Water Diver"));
  for (const s of SPECIALTIES) assert.ok(COURSES.includes(s.course), s.course);
  assert.equal(new Set(lower(COURSES)).size, COURSES.length);
});

test("splitTags and hasTag: comma-separated, trimmed, any case", () => {
  assert.deepEqual(splitTags(" boat, Night ,, boat "), ["boat", "Night"]);
  assert.deepEqual(splitTags(""), []);
  assert.deepEqual(splitTags(null), []);
  assert.equal(hasTag("boat, Night", "night"), true);
  assert.equal(hasTag("boat, Nightfall", "night"), false);
});

test("toggleTag adds a missing tag at the end and removes a present one in any case", () => {
  assert.equal(toggleTag("boat", "Deep"), "boat, Deep");
  assert.equal(toggleTag("", "Deep"), "Deep");
  assert.equal(toggleTag("boat, deep, night", "Deep"), "boat, night");
  assert.equal(toggleTag("deep", "DEEP"), "");
  assert.equal(toggleTag("boat", "  "), "boat");
});

test("tagSuggestions: your tags by use first, then PADI specialties; your spelling wins; current tags left out", () => {
  const yours = [{ tag: "boat", count: 5 }, { tag: "issue", count: 1 }, { tag: "quarry", count: 3 }];
  const got = tagSuggestions({ current: "Quarry", yours });
  assert.deepEqual(got.slice(0, 2), [{ tag: "boat", kind: "yours" }, { tag: "issue", kind: "yours" }]);
  // "Boat" the specialty is not offered again; "quarry" is already on the dive
  assert.equal(got.filter((s) => s.tag.toLowerCase() === "boat").length, 1);
  assert.ok(!got.some((s) => s.tag.toLowerCase() === "quarry"));
  const deep = got.find((s) => s.tag === "Deep");
  assert.deepEqual(deep, { tag: "Deep", kind: "specialty", course: "Deep Diver" });
  const kinds = got.map((s) => s.kind);
  assert.equal(kinds.lastIndexOf("yours") < kinds.indexOf("specialty"), true);
});

test("tagSuggestions: a specialty already on the dive is left out; with nothing yours, all specialties", () => {
  const got = tagSuggestions({ current: "deep", yours: [] });
  assert.equal(got.length, SPECIALTIES.length - 1);
  assert.ok(got.every((s) => s.kind === "specialty"));
  assert.ok(!got.some((s) => s.tag === "Deep"));
});

// --- the logbook list: tag filter and courses ---
import { courseRequest, rowVisible } from "../../../src/thermocline/static/js/logbook/list.js";

test("rowVisible: the text filter and the tag filter must both match; the tag must match exactly", () => {
  const row = { search: "42 | Salt Pier | Sam | Night, macro", tags: "Night, macro" };
  assert.equal(rowVisible(row, "", ""), true);
  assert.equal(rowVisible(row, "salt", "night"), true);
  assert.equal(rowVisible(row, "", "Macro"), true);
  assert.equal(rowVisible(row, "", "deep"), false);
  assert.equal(rowVisible(row, "wreck", "night"), false);
  assert.equal(rowVisible({ search: "Knight", tags: "" }, "", "night"), false);
});

test("courseRequest: adding to an existing course keeps its dives and adds the selected ones", () => {
  const courses = [{ id: 7, name: "Advanced Open Water Diver", dive_ids: [32, 33] }];
  assert.deepEqual(courseRequest({ course: "7" }, [34, 33, 35], courses), {
    method: "PATCH", url: "/api/courses/7", body: { dive_ids: [32, 33, 34, 35] },
  });
});

test("courseRequest: a new course is created with the selected dives; it needs a name", () => {
  assert.deepEqual(
    courseRequest({ course: "new", name: " Advanced Open Water Diver ", agency: " PADI ", instructor: "" }, [33, 32], []),
    { method: "POST", url: "/api/courses", body: { name: "Advanced Open Water Diver", agency: "PADI", instructor: "", dive_ids: [33, 32] } },
  );
  assert.throws(() => courseRequest({ course: "new", name: "  " }, [1], []), /name/i);
  assert.throws(() => courseRequest({ course: "99" }, [1], []), /course/i);
});
