// The logbook list (/logbook): units, the filter box, and totals over the visible rows.
import { getUnits, unitLabel } from "../units.js";
import { api, applyUnits } from "./common.js";
import { display } from "./edit.js";
import { batchChanges, batchSiteHref, hm, matches, rangeSelect, totals } from "./list.js";

const units = await getUnits();
applyUnits(document, units);

const table = document.getElementById("logbook-table");
const filter = document.getElementById("logbook-filter");
const count = document.getElementById("filter-count");

if (table) {
  const rows = [...table.tBodies[0].rows].map((tr) => ({
    tr,
    id: tr.dataset.id,
    search: tr.dataset.search,
    duration_s: tr.dataset.duration === "" ? null : Number(tr.dataset.duration),
    max_depth_m: tr.dataset.depth === "" ? null : Number(tr.dataset.depth),
  }));
  const out = (name) => document.querySelector(`[data-total="${name}"]`);

  let batch = null; // set below, once the rows are wired
  const update = () => {
    const q = filter.value.trim();
    const visible = rows.filter((r) => {
      const show = matches(r.search, q);
      r.tr.hidden = !show;
      return show;
    });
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
    count.textContent = q ? `${visible.length} of ${rows.length}` : "";
    const url = new URL(location.href);
    if (q) url.searchParams.set("q", q); else url.searchParams.delete("q");
    history.replaceState(null, "", url);
  };

  batch = setupBatch(rows);
  filter.value = new URL(location.href).searchParams.get("q") ?? "";
  filter.addEventListener("input", update);
  update();

  // the whole row opens the sheet; links inside it keep their own target
  table.addEventListener("click", (e) => {
    const tr = e.target.closest("tbody tr");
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
    if (!n) form.hidden = true;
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
  $("batch-edit-open").addEventListener("click", () => {
    form.hidden = false;
    status.textContent = "";
    form.querySelector("input").focus();
  });
  $("batch-cancel").addEventListener("click", () => { form.hidden = true; form.reset(); });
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
