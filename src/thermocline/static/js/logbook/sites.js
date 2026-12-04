// The sites page (/sites): sites grouped Country > Area > Site (ADR 0033). Select sites
// (shift-click for a range) and Set area, or Edit one of them (ADR 0039); click an area's
// name to rename it for all its sites; Fill in missing areas (POST /api/sites/fill-areas).
import { getUnits } from "../units.js";
import { api, applyUnits, editInPlace, readJson, toast } from "./common.js";
import { areaRequest, siteEditRequest, siteToEdit } from "./areas.js";
import { SITE_KINDS } from "../map/format.js";
import { rangeSelect } from "./list.js";

const units = await getUnits();
applyUnits(document, units);

const $ = (id) => document.getElementById(id);
const areas = readJson("area-data") ?? [];
const sites = readJson("site-data") ?? [];
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// --- select sites, then Set area
const bar = $("area-bar");
const boxes = [...document.querySelectorAll("input.pick")];
const order = boxes.map((b) => Number(b.dataset.id));
const picked = new Set();
let anchor = null;

function render() {
  for (const b of boxes) {
    b.checked = picked.has(Number(b.dataset.id));
    b.closest("tr").classList.toggle("picked", b.checked);
  }
  if (!bar) return;
  bar.hidden = picked.size === 0;
  $("area-count").textContent = `${plural(picked.size, "site")} selected`;
  const one = siteToEdit([...picked], sites);
  const editBtn = $("site-edit-open");
  editBtn.disabled = !one;
  editBtn.title = one ? `Edit ${one.name}` : "Select one site to edit it";
  // the form follows the selection: it closes once its site is no longer the only one picked
  const form = $("site-form");
  if (!form.hidden && (!one || String(one.id) !== form.dataset.id)) form.hidden = true;
}

for (const b of boxes) {
  b.addEventListener("click", (e) => {
    const id = Number(b.dataset.id);
    const ids = e.shiftKey && anchor != null ? rangeSelect(order, anchor, id) : [id];
    for (const x of ids) (b.checked ? picked.add(x) : picked.delete(x));
    anchor = id;
    render();
  });
}

if (bar) {
  $("area-clear").addEventListener("click", () => { picked.clear(); render(); });
  bar.addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = $("area-status");
    let body;
    try {
      body = areaRequest({ area: bar.elements.area.value }, [...picked], areas);
    } catch (err) {
      status.textContent = err.message;
      return;
    }
    status.textContent = "Saving…";
    try {
      const r = await api("POST", "/api/sites/area", body);
      status.textContent = `${plural(r.updated, "site")} now in ${body.area}.`;
      setTimeout(() => location.reload(), 400);
    } catch (err) {
      status.textContent = `Not saved: ${err.message}`;
    }
  });
}

// --- Edit one selected site: name, kind, area, country, notes, wishlist (PATCH /api/sites/<id>)
const siteForm = $("site-form");
if (siteForm) {
  const f = siteForm.elements;
  $("site-kind").replaceChildren(...SITE_KINDS.map((k) => Object.assign(document.createElement("option"), { value: k, textContent: k })));
  $("site-edit-open").addEventListener("click", () => {
    const site = siteToEdit([...picked], sites);
    if (!site) return;
    siteForm.dataset.id = String(site.id);
    // a shared site someone else added: only your wishlist and notes change (ADR 0055)
    const editable = site.editable !== false;
    for (const input of [f.name, f.kind, f.area, f.country]) input.disabled = !editable;
    $("site-form-title").textContent = editable
      ? `Editing ${site.name}.`
      : `${site.name} is a shared site someone else added: your wishlist and notes are yours to change.`;
    $("site-form-map").href = `/?site=${site.id}&lat=${site.lat}&lon=${site.lon}`;
    f.name.value = site.name;
    f.kind.value = site.kind;
    f.area.value = site.area;
    f.country.value = site.country;
    f.notes.value = site.notes;
    f.wishlist.checked = site.wishlist;
    $("site-status").textContent = "";
    siteForm.hidden = false;
    (editable ? f.name : f.notes).focus();
  });
  $("site-cancel").addEventListener("click", () => { siteForm.hidden = true; });
  siteForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = $("site-status");
    const site = sites.find((s) => String(s.id) === siteForm.dataset.id);
    const c = siteEditRequest(site, {
      name: f.name.value, kind: f.kind.value, area: f.area.value, country: f.country.value,
      notes: f.notes.value, wishlist: f.wishlist.checked,
    }, areas);
    if (!c.ok) { status.textContent = c.error; return; }
    if (!Object.keys(c.patch).length) { siteForm.hidden = true; return; }
    status.textContent = "Saving…";
    try {
      await api("PATCH", `/api/sites/${site.id}`, c.patch);
      status.textContent = "Saved.";
      setTimeout(() => location.reload(), 400);
    } catch (err) {
      status.textContent = `Not saved: ${err.message}`;
    }
  });
}

// --- rename an area for all its sites (keeps their country)
for (const name of document.querySelectorAll(".area-name")) {
  const row = name.closest("tr");
  const ids = row.dataset.ids.split(",").map(Number);
  const rename = async () => {
    if (name.classList.contains("editing")) return;
    const before = row.dataset.area;
    const text = await editInPlace(name, { value: before });
    const area = text?.trim();
    if (!area || area === before) { name.textContent = before; return; }
    try {
      await api("POST", "/api/sites/area", { site_ids: ids, area });
      location.reload();
    } catch (err) {
      toast(`Not renamed: ${err.message}`, true);
      name.textContent = before;
    }
  };
  name.addEventListener("click", rename);
  // e.target check: the editor's own Enter bubbles here once it has closed (it would reopen)
  name.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target === name) { e.preventDefault(); rename(); } });
}

// --- fill blanks from the nearest named site or OpenStreetMap
const fill = $("fill-areas");
if (fill) {
  fill.addEventListener("click", async () => {
    const status = $("fill-status");
    fill.disabled = true;
    status.textContent = "Looking up each site (about a second per site)…";
    try {
      const r = await api("POST", "/api/sites/fill-areas");
      status.textContent = `Filled ${plural(r.filled.length, "site")}` +
        (r.remaining ? `; ${r.remaining} still need an area or country.` : ".");
      setTimeout(() => location.reload(), 900);
    } catch (err) {
      status.textContent = `Could not fill: ${err.message}`;
      fill.disabled = false;
    }
  });
}

render();
