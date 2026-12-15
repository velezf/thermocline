// The logbook sheet (/dives/<id>): units, inline editing (PATCH /api/dives/<id>), the
// profile chart, the journal, ocean-conditions capture and the mini map.
import { getUnits, unitLabel } from "../units.js";
import { drawProfileChart } from "./profilechart.js";
import { parseInput, inputValue, display, normalizeTags } from "./edit.js";
import { applyUnits, readJson, api, toast, journalEditor, editInPlace } from "./common.js";
import { splitTags, tagSuggestions, toggleTag } from "./tags.js";

const dive = readJson("dive-data");
const yourTags = readJson("tag-data") ?? [];
const samples = readJson("dive-samples") ?? [];
const units = await getUnits();
const patchDive = (body) => api("PATCH", `/api/dives/${dive.id}`, body);

applyUnits(document, units);

// ---------------------------------------------------------------- fields

const NUMERIC = new Set(["depth", "pressure", "weight"]);

function renderField(el) {
  const { kind, si } = el.dataset;
  if (kind === "rating") return renderStars(el);
  if (kind === "tags") {
    el.replaceChildren(...normalizeTags(si ?? "").split(", ").filter(Boolean).map((t) => {
      const s = document.createElement("span");
      s.className = "tag"; s.textContent = t;
      return s;
    }));
  } else if (NUMERIC.has(kind)) {
    el.textContent = si === "" || si == null ? "" : display(kind, si, units);
  } else {
    el.textContent = si ?? "";
  }
}

function renderStars(el) {
  const rating = Number(el.dataset.si || 0);
  el.classList.add("stars");
  el.removeAttribute("role");
  el.removeAttribute("tabindex");
  el.title = "Rate this dive (click the same star again to clear)";
  el.replaceChildren(...[1, 2, 3, 4, 5].map((n) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = n <= rating ? "★" : "☆";
    b.className = n <= rating ? "on" : "";
    b.setAttribute("aria-label", `${n} star${n > 1 ? "s" : ""}`);
    b.setAttribute("aria-pressed", String(n === rating));
    b.addEventListener("click", () => save(el, n === rating ? null : n));
    return b;
  }));
}

async function save(el, value) {
  const field = el.dataset.field;
  const old = el.dataset.si;
  el.classList.add("saving");
  try {
    const updated = await patchDive({ [field]: value });
    const fresh = updated && field in updated ? updated[field] : value;
    el.dataset.si = fresh == null ? "" : String(fresh);
    if (field === "title") nameThePage(el.dataset.si);
    toast("Saved");
  } catch (err) {
    el.dataset.si = old;
    toast(`Not saved: ${err.message}`, true);
  } finally {
    el.classList.remove("saving");
    renderField(el);
  }
}

// The browser tab follows the title: "Dive 2 · Navigation · Lake Allure · Thermocline".
function nameThePage(title) {
  const number = dive.dive_number ?? "—";
  document.title = [`Dive ${number}`, title, dive.site?.name, "Thermocline"].filter(Boolean).join(" · ");
}

// Tags: a picker under the field. Chips on the dive (click to remove), a box for a new
// tag, then your tags and PADI specialty dives to add with one click (ADR 0031). Each
// change saves at once, like the rating stars.
function openTagPicker(el) {
  if (el.nextElementSibling?.classList.contains("tag-picker")) return;
  const panel = document.createElement("div");
  panel.className = "tag-picker no-print";
  panel.setAttribute("role", "group");
  panel.setAttribute("aria-label", "Edit tags");
  const onRow = document.createElement("div");
  const input = Object.assign(document.createElement("input"), {
    type: "text", placeholder: "New tag, then Enter", autocomplete: "off",
  });
  input.setAttribute("aria-label", "New tag");
  const yoursRow = document.createElement("div");
  const specialRow = document.createElement("div");
  const done = Object.assign(document.createElement("button"), { type: "button", className: "btn btn-quiet", textContent: "Done" });
  const actions = document.createElement("div");
  actions.className = "tag-picker-actions";
  actions.append(input, done);
  panel.append(onRow, actions, yoursRow, specialRow);
  el.after(panel);

  const close = () => { panel.remove(); el.focus(); };
  const chip = (text, className, title, onClick) => {
    const b = Object.assign(document.createElement("button"), { type: "button", className, textContent: text, title });
    b.addEventListener("click", onClick);
    return b;
  };
  const row = (box, label, chips) => {
    box.className = "tag-picker-row";
    box.hidden = !chips.length && label !== "On this dive";
    const h = Object.assign(document.createElement("span"), { className: "tag-picker-label", textContent: label });
    box.replaceChildren(h, ...(chips.length ? chips : [Object.assign(document.createElement("em"), { textContent: "none yet" })]));
  };
  async function change(next) {
    if (next === (el.dataset.si ?? "") || panel.classList.contains("busy")) return;
    panel.classList.add("busy");
    await save(el, next);
    panel.classList.remove("busy");
    render();
  }
  function render() {
    const current = el.dataset.si ?? "";
    row(onRow, "On this dive", splitTags(current).map((t) =>
      chip(`${t} ×`, "tag tag-on", `Remove ${t}`, () => change(toggleTag(current, t)))));
    const offered = tagSuggestions({ current, yours: yourTags });
    const add = (t) => () => change(normalizeTags(`${current}, ${t}`));
    row(yoursRow, "Your tags", offered.filter((o) => o.kind === "yours").map((o) =>
      chip(o.tag, "tag tag-suggest tag-yours", "Add this tag", add(o.tag))));
    row(specialRow, "PADI specialty dives", offered.filter((o) => o.kind === "specialty").map((o) =>
      chip(o.tag, "tag tag-suggest tag-specialty", `PADI specialty: ${o.course}`, add(o.tag))));
  }
  input.addEventListener("keydown", async (e) => {
    if (e.key === "Escape") { e.preventDefault(); close(); return; }
    if (e.key !== "Enter") return;
    e.preventDefault();
    const v = input.value.trim();
    if (!v) return;
    input.value = "";
    await change(normalizeTags(`${el.dataset.si ?? ""}, ${v}`));
    input.focus();
  });
  done.addEventListener("click", close);
  render();
  input.focus();
}

async function startEdit(el) {
  if (el.classList.contains("editing") || el.classList.contains("saving")) return;
  if (el.dataset.kind === "tags") { openTagPicker(el); return; }
  const { kind, si } = el.dataset;
  const text = await editInPlace(el, {
    value: inputValue(kind, si === "" ? null : si, units),
    inputMode: NUMERIC.has(kind) ? "decimal" : undefined,
    suffix: NUMERIC.has(kind) ? unitLabel[kind](units) : undefined,
  });
  if (text === null) return;
  const parsed = parseInput(kind, text, units);
  if (parsed.error) { toast(parsed.error, true); renderField(el); return; }
  const unchanged = NUMERIC.has(kind)
    ? inputValue(kind, parsed.value, units) === inputValue(kind, si === "" ? null : si, units)
    : (parsed.value ?? "") === (si ?? "");
  if (unchanged) { renderField(el); return; }
  await save(el, parsed.value);
}

for (const el of document.querySelectorAll(".field[data-field]")) {
  renderField(el);
  if (el.dataset.kind === "rating") continue;
  el.addEventListener("click", () => startEdit(el));
  el.addEventListener("keydown", (e) => {
    // e.target check: the editor's own Enter bubbles here once it has closed (it would reopen)
    if ((e.key === "Enter" || e.key === "F2") && e.target === el) {
      e.preventDefault();
      startEdit(el);
    }
  });
}

// ---------------------------------------------------------------- profile

const buddyLines = (readJson("together-data") ?? []).map((b) => b.samples);
drawProfileChart(document.getElementById("profile-chart"), samples, units, buddyLines);

// ---------------------------------------------------------------- journal

const journal = document.getElementById("journal");
if (journal) {
  journalEditor(journal, { initial: dive.journal, save: (text) => patchDive({ journal: text }) });
}

// ---------------------------------------------------------------- sharing (ADR 0057)

const audience = document.getElementById("dive-audience");
const notesShared = document.getElementById("notes-shared");
const syncSharing = () => { notesShared.disabled = audience.value === "private"; };
async function share(control, body, undo) {
  control.disabled = true;
  try {
    await patchDive(body);
    toast("Saved");
  } catch (err) {
    undo();
    toast(`Not saved: ${err.message}`, true);
  } finally {
    control.disabled = false;
    syncSharing();
  }
}
let shownTo = audience.value;
audience.addEventListener("change", () => share(audience, { audience: audience.value }, () => { audience.value = shownTo; })
  .then(() => { shownTo = audience.value; }));
notesShared.addEventListener("change", () => share(notesShared, { notes_shared: notesShared.checked },
  () => { notesShared.checked = !notesShared.checked; }));
syncSharing();

// ---------------------------------------------------------------- ocean conditions

const capture = document.querySelector('[data-action="capture-conditions"]');
if (capture) {
  const status = capture.parentElement.querySelector(".status");
  capture.addEventListener("click", async () => {
    capture.disabled = true;
    status.textContent = "Fetching the ocean for that day…";
    status.classList.remove("error");
    try {
      await api("POST", capture.dataset.url);
      location.reload();
    } catch (err) {
      status.textContent = `Could not capture: ${err.message}`;
      status.classList.add("error");
      capture.disabled = false;
    }
  });
}

// ---------------------------------------------------------------- mini map

async function miniMap() {
  const el = document.getElementById("minimap");
  if (!el) return;
  const { lat, lon, name, tiles, maxzoom, attribution, href, landTiles, landMinzoom, landAttribution } = el.dataset;
  let gl, gapTiles, installGapProtocol;
  try {
    // "maplibre-gl" resolves through the page's import map (pin owned by thermocline.web).
    gl = await import("maplibre-gl");
    // Same treatment as the home map: missing ocean tiles load transparent over World Topo.
    ({ gapTiles, installGapProtocol } = await import("../map/basemaps.js"));
    installGapProtocol(gl);
  } catch {
    el.innerHTML = "";
    const a = document.createElement("a");
    a.href = href; a.textContent = "Open on the map";
    el.classList.add("minimap-empty"); el.append(a);
    return;
  }
  const center = [Number(lon), Number(lat)];
  const map = new gl.Map({
    container: el,
    style: {
      version: 8,
      sources: {
        // World Topo under the ocean tiles shows where those are missing (inland, zoomed in).
        land: { type: "raster", tiles: [landTiles], tileSize: 256, maxzoom: 19, attribution: landAttribution },
        ocean: { type: "raster", tiles: [gapTiles(tiles)], tileSize: 256, maxzoom: Number(maxzoom), attribution },
      },
      layers: [
        { id: "land", type: "raster", source: "land", minzoom: Number(landMinzoom) },
        { id: "ocean", type: "raster", source: "ocean" },
      ],
    },
    center, zoom: 9, scrollZoom: false, attributionControl: { compact: true },
  });
  map.addControl(new gl.NavigationControl({ showCompass: false }), "top-right");
  const accent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim();
  new gl.Marker({ color: accent || undefined })
    .setLngLat(center)
    .setPopup(new gl.Popup({ offset: 24, closeButton: false }).setText(name))
    .addTo(map);
  el.title = "Double-click to open on the main map";
  map.on("dblclick", (e) => { e.preventDefault(); location.href = href; });
}

miniMap();
