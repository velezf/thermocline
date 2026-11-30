// The logbook list (/logbook): units, the filter box and tag filter, totals over the
// visible rows, course header rows, and batch actions on selected dives.
import { getUnits, unitLabel } from "../units.js";
import { api, applyUnits, readJson } from "./common.js";
import { display, normalizeTags } from "./edit.js";
import { batchChanges, batchSiteHref, courseRequest, hm, rangeSelect, rowVisible, totals } from "./list.js";
import { COURSES } from "./padi.js";
import { tagSuggestions } from "./tags.js";

const units = await getUnits();
applyUnits(document, units);

const table = document.getElementById("logbook-table");
const filter = document.getElementById("logbook-filter");
const count = document.getElementById("filter-count");
const tagBox = document.getElementById("tag-filter");
const yourTags = readJson("tag-data") ?? [];
const courses = readJson("course-data") ?? [];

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
    search: tr.dataset.search,
    tags: tr.dataset.tags,
    duration_s: tr.dataset.duration === "" ? null : Number(tr.dataset.duration),
    max_depth_m: tr.dataset.depth === "" ? null : Number(tr.dataset.depth),
  }));
  const courseRows = [...table.tBodies[0].querySelectorAll("tr.course-row")];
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
    // a course header shows while any of its dives does
    for (const cr of courseRows) cr.hidden = !rows.some((r) => r.run === cr.dataset.run && !r.tr.hidden);
    renderTagFilter();
    batch?.dropHidden();
    const t = totals(visible);
    out("dives").textContent = t.dives;
    out("bottom").textContent = hm(t.bottom_s);
    const deep = out("deepest");
    if (t.deepest) {
      const a = document.createElement("a");
      a.href = `/dives/${t.deepest.id}`;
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

  // the whole row opens the sheet; links, checkboxes and tag chips keep their own action
  table.addEventListener("click", (e) => {
    const chip = e.target.closest("button.tag[data-tag]");
    if (chip) {
      tag = tag.toLowerCase() === chip.dataset.tag.toLowerCase() ? "" : chip.dataset.tag;
      update();
      return;
    }
    const tr = e.target.closest("tbody tr[data-id]");
    if (tr && !e.target.closest("a, .pick-col")) location.href = `/dives/${tr.dataset.id}`;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && document.activeElement !== filter) { e.preventDefault(); filter.focus(); }
  });
}

// Batch edit: pick rows (shift-click for a range), then Change site (the picker on exactly
// those dives) or Edit details (POST /api/dives/edit-bulk; blank fields keep each dive's).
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
    if (!n) { form.hidden = true; $("course-form").hidden = true; }
    $("batch-count").textContent = `${n} dive${n === 1 ? "" : "s"} selected`;
    $("batch-site").href = batchSiteHref(ids);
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
  const courseForm = $("course-form");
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
    form.hidden = false;
    courseForm.hidden = true;
    status.textContent = "";
    renderSuggestions();
    form.querySelector("input").focus();
  });
  $("batch-cancel").addEventListener("click", () => { form.hidden = true; form.reset(); });
  setupCourseForm(courseForm, () => [...picked], () => { form.hidden = true; });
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
    status.textContent = "Saving…";
    try {
      const r = await api("POST", "/api/dives/edit-bulk", { dive_ids: [...picked], changes });
      status.textContent = `Saved to ${r.updated} dive${r.updated === 1 ? "" : "s"}.`;
      setTimeout(() => location.reload(), 500);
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

// Add to course: an existing course gains the selected dives, or a new one is made with
// them (POST/PATCH /api/courses). Grouping never merges dives (ADR 0030).
function setupCourseForm(form, selected, onOpen) {
  const $ = (id) => document.getElementById(id);
  const choice = $("course-choice");
  const status = $("course-status");
  $("course-names").replaceChildren(...COURSES.map((name) => Object.assign(document.createElement("option"), { value: name })));
  choice.replaceChildren(
    ...courses.map((c) => Object.assign(document.createElement("option"), {
      value: String(c.id), textContent: `${c.name}${c.agency ? ` (${c.agency})` : ""} · ${c.dive_ids.length} dive${c.dive_ids.length === 1 ? "" : "s"}`,
    })),
    Object.assign(document.createElement("option"), { value: "new", textContent: "New course…" }),
  );
  choice.value = courses.length ? String(courses[0].id) : "new";
  const showNew = () => {
    for (const el of form.querySelectorAll(".new-course")) el.hidden = choice.value !== "new";
  };
  choice.addEventListener("change", showNew);
  $("batch-course-open").addEventListener("click", () => {
    onOpen();
    form.hidden = false;
    status.textContent = "";
    showNew();
    (choice.value === "new" ? form.elements.name : choice).focus();
  });
  $("course-cancel").addEventListener("click", () => { form.hidden = true; });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    let req;
    try {
      req = courseRequest(Object.fromEntries(new FormData(form)), selected(), courses);
    } catch (err) {
      status.textContent = err.message;
      return;
    }
    status.textContent = "Saving…";
    try {
      const course = await api(req.method, req.url, req.body);
      status.textContent = `${course.name}: ${course.dive_ids.length} dive${course.dive_ids.length === 1 ? "" : "s"}.`;
      setTimeout(() => location.reload(), 500);
    } catch (err) {
      status.textContent = `Could not save: ${err.message}`;
    }
  });
}
