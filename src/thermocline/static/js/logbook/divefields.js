// A dive entered by hand (ADR 0052): the form's values, typed in display units, <-> the
// API's SI fields (docs/api.md, POST and PATCH /api/dives). The conversion factors live only
// in units.js; the inverses come from them here and in edit.js. Pure.
import { convert } from "../units.js";
import { inputValue, normalizeTags, parseInput } from "./edit.js";

const text = (v) => String(v ?? "").trim();
const number = (v) => Number(text(v).replace(",", "."));
const fail = (message) => { throw new Error(message); };

// A temperature typed in display units -> {value} in °C (null when blank) or {error}.
// Unlike the other quantities it may be below zero, and °F is offset as well as scaled.
export function parseTemp(raw, units) {
  if (!text(raw)) return { value: null };
  const v = number(raw);
  if (!Number.isFinite(v)) return { error: "Enter a temperature" };
  const zero = convert.temp(0, units);
  return { value: (v - zero) / (convert.temp(1, units) - zero) };
}

const tempInput = (c, units) => (c == null ? "" : String(+convert.temp(c, units).toFixed(1)));

// depth, pressure or weight in display units -> SI, or null when blank and not required.
function measure(kind, raw, units, label, required = false) {
  if (!text(raw)) return required ? fail(`${label}: enter a number above 0`) : null;
  const parsed = parseInput(kind, raw, units);
  if (parsed.error) fail(`${label}: ${parsed.error.toLowerCase()}`);
  if (required && !(parsed.value > 0)) fail(`${label}: enter a number above 0`);
  return parsed.value;
}

function temperature(raw, units, label) {
  const parsed = parseTemp(raw, units);
  return parsed.error ? fail(`${label}: ${parsed.error.toLowerCase()}`) : parsed.value;
}

function startLocal(form) {
  const date = text(form.date), clock = text(form.time);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) fail("Date: enter the day of the dive");
  if (!/^\d{2}:\d{2}(:\d{2})?$/.test(clock)) fail("Time in: enter when the dive started");
  return `${date}T${clock}`;
}

function diveNumber(raw) {
  if (!text(raw)) return null;
  if (!/^\d+$/.test(text(raw)) || Number(text(raw)) < 1) fail("Dive number: a whole number above 0, or blank");
  return Number(text(raw));
}

function durationS(raw) {
  const minutes = number(raw);
  const seconds = Math.round(minutes * 60);
  if (!text(raw) || !Number.isFinite(minutes) || seconds < 1) fail("Bottom time: enter the minutes underwater");
  return seconds;
}

// One mix from O₂ and He percentages -> [{o2, he}] in fractions, or [] when both are blank.
function gases(o2Raw, heRaw) {
  if (!text(o2Raw) && !text(heRaw)) return [];
  const o2 = number(o2Raw), he = text(heRaw) ? number(heRaw) : 0;
  if (!text(o2Raw) || !Number.isFinite(o2) || o2 <= 0 || o2 > 100) fail("O₂ %: enter the oxygen percentage, above 0 and at most 100");
  if (!Number.isFinite(he) || he < 0 || he >= 100) fail("He %: enter the helium percentage, or leave it blank");
  if (o2 + he > 100) fail("O₂ and He add up to more than 100%");
  return [{ o2: o2 / 100, he: he / 100 }];
}

// The core fields (form strings) -> the API's fields. Blank optional ones are null, so a
// PATCH clears them. Throws Error("<field>: <what to do>") on bad input; rules across
// fields (average deeper than max, ...) are the API's.
export function coreBody(form, units) {
  return {
    start_local: startLocal(form),
    dive_number: diveNumber(form.dive_number),
    duration_s: durationS(form.duration_min),
    max_depth_m: measure("depth", form.max_depth, units, "Max depth", true),
    avg_depth_m: measure("depth", form.avg_depth, units, "Avg depth"),
    min_temp_c: temperature(form.min_temp, units, "Water temp, low"),
    max_temp_c: temperature(form.max_temp, units, "Water temp, high"),
    dive_mode: text(form.dive_mode) || null,
    gases: gases(form.o2, form.he),
  };
}

const LOGBOOK_TEXT = ["title", "buddy", "divemaster", "tank", "suit", "entry", "journal"];
const LOGBOOK_MEASURES = [
  ["start_pressure", "start_pressure_bar", "pressure", "Start pressure"],
  ["end_pressure", "end_pressure_bar", "pressure", "End pressure"],
  ["weight", "weight_kg", "weight", "Weight"],
  ["visibility", "visibility_m", "depth", "Visibility"],
];

// The whole /dives/new form -> the POST /api/dives body: the core fields, the site (null:
// the Inbox) and the logbook fields that were filled in.
export function newDiveBody(form, units) {
  const body = { ...coreBody(form, units), site_id: text(form.site_id) ? Number(text(form.site_id)) : null };
  for (const key of LOGBOOK_TEXT) if (text(form[key])) body[key] = text(form[key]);
  const tags = normalizeTags(form.tags ?? "");
  if (tags) body.tags = tags;
  for (const [name, key, kind, label] of LOGBOOK_MEASURES) {
    const value = measure(kind, form[name], units, label);
    if (value != null) body[key] = value;
  }
  if (text(form.rating)) {
    const rating = parseInput("rating", form.rating, units);
    if (rating.error) fail(rating.error);
    body.rating = rating.value;
  }
  return body;
}

const percent = (fraction) => (fraction ? String(+(fraction * 100).toFixed(1)) : "");

// A stored dive (the `Dive` shape, SI) -> the core fields' form strings, in display units.
export function coreForm(dive, units) {
  const [date = "", clock = ""] = String(dive.start_local ?? "").split("T");
  const gas = (dive.gases ?? [])[0];
  return {
    date,
    time: clock.slice(0, 5),
    dive_number: dive.dive_number == null ? "" : String(dive.dive_number),
    duration_min: dive.duration_s == null ? "" : String(+(dive.duration_s / 60).toFixed(1)),
    max_depth: inputValue("depth", dive.max_depth_m, units),
    avg_depth: inputValue("depth", dive.avg_depth_m, units),
    min_temp: tempInput(dive.min_temp_c, units),
    max_temp: tempInput(dive.max_temp_c, units),
    dive_mode: dive.dive_mode ?? "",
    o2: percent(gas?.o2),
    he: percent(gas?.he),
  };
}

// The fields of `after` whose values differ from `before` (compared as JSON): what a PATCH
// sends, so an untouched field keeps its stored precision.
export function changes(before, after) {
  return Object.fromEntries(
    Object.entries(after).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(before[key])),
  );
}
