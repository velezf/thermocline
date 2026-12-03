// The logbook list (/logbook): units, the filter box and tag filter, totals over the
// visible rows, trip and course header rows, batch actions on selected dives, and combined
// dives (one row per combination, Combine in the batch bar, the "Combine?" hints; ADR 0051).
import { getUnits, unitLabel } from "../units.js";
import { api, applyUnits, readJson } from "./common.js";
import { combineConfirm, combineRequest, diveIdsOf, rowCount, rowDiveIds } from "./combine.js";
import { display, normalizeTags } from "./edit.js";
import { batchChanges, batchSiteHref, courseRequest, hm, rangeSelect, rowVisible, totals, tripRequest } from "./list.js";
import { COURSES } from "./padi.js";
import { placeOf, scrollFor } from "./place.js";
import { tagSuggestions } from "./tags.js";

const units = await getUnits();
applyUnits(document, units);

const table = document.getElementById("logbook-table");
const filter = document.getElementById("logbook-filter");
const count = document.getElementById("filter-count");
const tagBox = document.getElementById("tag-filter");
const yourTags = readJson("tag-data") ?? [];
const courses = readJson("course-data") ?? [];
const trips = readJson("trip-data") ?? [];
// the logbook list scrolls inside <main> (logbook.css); reloads keep its place (here, reloadAt)
const scroller = document.querySelector("main") ?? document.scrollingElement;
const PLACE_KEY = "logbook-place";

// A chip for a tag suggestion; `title` explains a PADI specialty.
function suggestionChip({ tag, kind, course }, onPick) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = `tag tag-suggest tag-${kind}`;
  b.textContent = tag;
  b.title = kind === "specialty" ? `PADI specialty: ${course}` : "One of your tags";
  b.addEventListener("click", () => onPick(tag));
  return b;
}

if (table) {
  const rows = [...table.tBodies[0].querySelectorAll("tr[data-id]")].map((tr) => ({
    tr,
    id: tr.dataset.id,
    run: tr.dataset.run ?? null,
    tripRun: tr.dataset.tripRun ?? null,
    search: tr.dataset.search,
    tags: tr.dataset.tags,
    duration_s: tr.dataset.duration === "" ? null : Number(tr.dataset.duration),
    max_depth_m: tr.dataset.depth === "" ? null : Number(tr.dataset.depth),
    diveIds: rowDiveIds(tr.dataset),
    href: tr.dataset.href ?? `/dives/${tr.dataset.id}`,
  }));
  const courseRows = [...table.tBodies[0].querySelectorAll("tr.course-row")];
  const tripRows = [...table.tBodies[0].querySelectorAll("tr.trip-row")];
  const hintRows = [...table.tBodies[0].querySelectorAll("tr.combine-hint")];
  const out = (name) => document.querySelector(`[data-total="${name}"]`);
  let tag = new URL(location.href).searchParams.get("tag") ?? "";

  function renderTagFilter() {
    tagBox.hidden = !tag;
    if (!tag) { tagBox.replaceChildren(); return; }
    const b = document.createElement("button");
    b.type = "button";
    b.className = "tag tag-active";
    b.title = "Show every tag again";
    b.textContent = `${tag} ×`;
    b.addEventListener("click", () => { tag = ""; update(); });
    tagBox.replaceChildren("Tagged ", b);
  }

  let batch = null; // set below, once the rows are wired
  const update = () => {
    const q = filter.value.trim();
    const visible = rows.filter((r) => {
      const show = rowVisible(r, q, tag);
      r.tr.hidden = !show;
      return show;
    });
    // a trip or course header shows while any of its dives does
    const anyShown = (key, value) => rows.some((r) => r[key] === value && !r.tr.hidden);
    for (const h of courseRows) h.hidden = !anyShown("run", h.dataset.run);
    for (const h of tripRows) h.hidden = !anyShown("tripRun", h.dataset.tripRun);
    // a "Combine?" hint shows while both of its dives do
    const hiddenIds = new Set(rows.filter((r) => r.tr.hidden).map((r) => r.id));
    for (const h of hintRows) h.hidden = h.dataset.between.split(",").some((id) => hiddenIds.has(id));
    renderTagFilter();
    batch?.dropHidden();
    const t = totals(visible);
    out("dives").textContent = t.dives;
    out("bottom").textContent = hm(t.bottom_s);
    const deep = out("deepest");
    if (t.deepest) {
      const a = document.createElement("a");
      a.href = t.deepest.href;
      a.textContent = display("depth", t.deepest.max_depth_m, units);
      deep.replaceChildren(a);
    } else deep.textContent = "—";
    count.textContent = q || tag ? `${visible.length} of ${rows.length}` : "";
    const url = new URL(location.href);
    if (q) url.searchParams.set("q", q); else url.searchParams.delete("q");
    if (tag) url.searchParams.set("tag", tag); else url.searchParams.delete("tag");
    history.replaceState(null, "", url);
  };

  batch = setupBatch(rows);
  filter.value = new URL(location.href).searchParams.get("q") ?? "";
  filter.addEventListener("input", update);
  update();
  restorePlace(rows);

  // the whole row opens the sheet (a combination's view); links, checkboxes, tag chips and
  // the "Combine?" hints keep their own action
  table.addEventListener("click", (e) => {
    const chip = e.target.closest("button.tag[data-tag]");
    if (chip) {
      tag = tag.toLowerCase() === chip.dataset.tag.toLowerCase() ? "" : chip.dataset.tag;
      update();
      return;
    }
    const hint = e.target.closest("button.combine-suggest");
    if (hint) { combinePair(hint, rows); return; }
    const tr = e.target.closest("tbody tr[data-id]");
    if (tr && !e.target.closest("a, .pick-col")) location.href = tr.dataset.href ?? `/dives/${tr.dataset.id}`;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && document.activeElement !== filter) { e.preventDefault(); filter.focus(); }
  });
}

// A "Combine?" hint: after a confirmation, the two rows become one combination (ADRs 0051,
// 0053).
async function combinePair(button, rows) {
  if (!confirm(combineConfirm(button.dataset.names))) return;
  const place = here(rows);
  const status = button.parentElement.querySelector(".hint-status");
  button.disabled = true;
  try {
    await api("POST", "/api/combinations", { dive_ids: button.dataset.ids.split(",").map(Number) });
    reloadAt(place);
  } catch (err) {
    button.disabled = false;
    status.textContent = `Not combined: ${err.message}`;
  }
}

// Reloading keeps the reader's place (place.js): the first row in view goes back to the same
// spot, so acting halfway down the log does not jump to the top. The list scrolls inside
// <main> (logbook.css), whose position the browser does not restore on a reload. The place is
// taken when the action is clicked, before its status text can grow the sticky batch bar and
// shift the list, and saved for this tab only, read once.
function measure(rows, withBottom) {
  return rows.filter((r) => !r.tr.hidden).map((r) => {
    const box = r.tr.getBoundingClientRect();
    return withBottom ? { diveIds: r.diveIds, top: box.top, bottom: box.bottom } : { diveIds: r.diveIds, top: box.top };
  });
}

function here(rows) {
  return { url: location.href, ...placeOf(measure(rows, true), scroller.scrollTop) };
}

function reloadAt(place) {
  sessionStorage.setItem(PLACE_KEY, JSON.stringify(place));
  location.reload();
}

function restorePlace(rows) {
  const saved = sessionStorage.getItem(PLACE_KEY);
  if (!saved) return;
  sessionStorage.removeItem(PLACE_KEY);
  const place = JSON.parse(saved);
  if (place.url === location.href) scroller.scrollTo(0, scrollFor(place, measure(rows, false), scroller.scrollTop));
}

// Batch edit: pick rows (shift-click for a range), then Change site (the picker on exactly
// those dives), Edit details (POST /api/dives/edit-bulk; blank fields keep each dive's), Add
// to trip, Add to course or Combine. One form is open at a time. A combined row stands for
// every part, so each action applies to all of them.
function setupBatch(rows) {
  const $ = (id) => document.getElementById(id);
  const bar = $("batch-bar");
  const form = $("batch-form");
  const status = $("batch-status");
  const all = $("pick-all");
  const picked = new Set();
  let anchor = null;
  $("batch-weight-unit").textContent = unitLabel.weight(units);
  const boxes = new Map(rows.map((r) => [Number(r.id), r.tr.querySelector("input.pick")]));
  const shown = () => rows.filter((r) => !r.tr.hidden).map((r) => Number(r.id));

  function render() {
    for (const [id, box] of boxes) {
      box.checked = picked.has(id);
      box.closest("tr").classList.toggle("picked", picked.has(id));
    }
    const n = picked.size;
    const ids = shown().filter((id) => picked.has(id));
    bar.hidden = n === 0;
    if (!n) for (const f of forms) f.hidden = true;
    $("batch-count").textContent = `${n} dive${n === 1 ? "" : "s"} selected`;
    $("batch-site").href = batchSiteHref(diveIdsOf(rows, ids));
    $("batch-combine").disabled = n < 2;
    $("combine-status").textContent = "";
    $("batch-save").textContent = `Save to ${n} dive${n === 1 ? "" : "s"}`;
    const vis = shown();
    all.checked = vis.length > 0 && vis.every((id) => picked.has(id));
    all.indeterminate = !all.checked && vis.some((id) => picked.has(id));
  }

  for (const [id, box] of boxes) {
    box.addEventListener("click", (e) => {
      const on = box.checked;
      const ids = e.shiftKey && anchor != null ? rangeSelect(shown(), anchor, id) : [id];
      for (const x of ids) (on ? picked.add(x) : picked.delete(x));
      anchor = id;
      render();
    });
  }
  all.addEventListener("click", () => {
    for (const id of shown()) (all.checked ? picked.add(id) : picked.delete(id));
    render();
  });
  $("batch-clear").addEventListener("click", () => { picked.clear(); render(); });
  const forms = [form, $("trip-form"), $("course-form")];
  // opening a form scrolls up to it (the forms sit above the list), so the place to come back
  // to after saving is the one from before the first form opened
  let before = null;
  const openOnly = (f) => {
    if (forms.every((x) => x.hidden)) before = here(rows);
    for (const x of forms) x.hidden = x !== f;
  };
  const placeBefore = () => before ?? here(rows);
  const tagsInput = form.elements.tags;
  const suggestBox = $("batch-tag-suggestions");
  function renderSuggestions() {
    const chips = tagSuggestions({ current: tagsInput.value, yours: yourTags }).map((s) =>
      suggestionChip(s, (t) => {
        tagsInput.value = normalizeTags(`${tagsInput.value}, ${t}`);
        renderSuggestions();
      }));
    suggestBox.replaceChildren(...chips);
  }
  tagsInput.addEventListener("input", renderSuggestions);
  $("batch-edit-open").addEventListener("click", () => {
    openOnly(form);
    status.textContent = "";
    renderSuggestions();
    form.querySelector("input").focus();
  });
  $("batch-cancel").addEventListener("click", () => { form.hidden = true; form.reset(); });
  const selected = () => diveIdsOf(rows, picked);
  $("batch-combine").addEventListener("click", async () => {
    const status = $("combine-status");
    let req;
    try {
      req = combineRequest(rows, picked);
    } catch (err) {
      status.textContent = err.message;
      return;
    }
    if (!confirm(combineConfirm(`the ${picked.size} selected dives`))) return;
    const place = here(rows);
    status.textContent = "Combining…";
    try {
      await api(req.method, req.url, req.body);
      reloadAt(place);
    } catch (err) {
      status.textContent = `Not combined: ${err.message}`;
    }
  });
  $("course-names").replaceChildren(...COURSES.map((name) => Object.assign(document.createElement("option"), { value: name })));
  setupGroupForm({
    kind: "course", groups: courses, newFields: ".new-course", selected, openOnly, placeBefore, request: courseRequest, rows,
    label: (c) => `${c.name}${c.agency ? ` (${c.agency})` : ""}`,
  });
  setupGroupForm({
    kind: "trip", groups: trips, newFields: ".new-trip-name", selected, openOnly, placeBefore, request: tripRequest, rows,
    label: (tr) => tr.name,
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    let changes;
    try {
      changes = batchChanges(Object.fromEntries(new FormData(form)), units);
    } catch (err) {
      status.textContent = err.message;
      return;
    }
    if (!Object.keys(changes).length) {
      status.textContent = "Fill in at least one field.";
      return;
    }
    const place = placeBefore();
    status.textContent = "Saving…";
    try {
      const r = await api("POST", "/api/dives/edit-bulk", { dive_ids: selected(), changes });
      status.textContent = `Saved to ${r.updated} dive${r.updated === 1 ? "" : "s"}.`;
      setTimeout(() => reloadAt(place), 500);
    } catch (err) {
      status.textContent = `Could not save: ${err.message}`;
    }
  });
  render();
  return {
    // A dive hidden by the filter is dropped from the selection, so nothing unseen gets edited.
    dropHidden() {
      for (const r of rows) if (r.tr.hidden) picked.delete(Number(r.id));
      render();
    },
  };
}

// Add to trip / Add to course: an existing trip or course gains the selected dives, or a new
// one is made with them (POST/PATCH /api/trips, /api/courses). Grouping never merges dives
// (ADRs 0030, 0037). Element ids follow `kind`: batch-<kind>-open, <kind>-form, -choice, ...
// Sizes count the logbook's rows, so a combination counts once (ADR 0051).
function setupGroupForm({ kind, groups, newFields, selected, openOnly, placeBefore, request, label, rows }) {
  const $ = (id) => document.getElementById(id);
  const form = $(`${kind}-form`);
  const choice = $(`${kind}-choice`);
  const status = $(`${kind}-status`);
  const dives = (ids) => { const n = rowCount(ids, rows); return `${n} dive${n === 1 ? "" : "s"}`; };
  choice.replaceChildren(
    ...groups.map((g) => Object.assign(document.createElement("option"), {
      value: String(g.id), textContent: `${label(g)} · ${dives(g.dive_ids)}`,
    })),
    Object.assign(document.createElement("option"), { value: "new", textContent: `New ${kind}…` }),
  );
  choice.value = groups.length ? String(groups[0].id) : "new";
  const showNew = () => {
    for (const el of form.querySelectorAll(newFields)) el.hidden = choice.value !== "new";
  };
  choice.addEventListener("change", showNew);
  $(`batch-${kind}-open`).addEventListener("click", () => {
    openOnly(form);
    status.textContent = "";
    showNew();
    (choice.value === "new" ? form.elements.name : choice).focus();
  });
  $(`${kind}-cancel`).addEventListener("click", () => { form.hidden = true; });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    let req;
    try {
      req = request(Object.fromEntries(new FormData(form)), selected(), groups);
    } catch (err) {
      status.textContent = err.message;
      return;
    }
    const place = placeBefore();
    status.textContent = "Saving…";
    try {
      const g = await api(req.method, req.url, req.body);
      status.textContent = `${g.name}: ${dives(g.dive_ids)}.`;
      setTimeout(() => reloadAt(place), 500);
    } catch (err) {
      status.textContent = `Could not save: ${err.message}`;
    }
  });
}
