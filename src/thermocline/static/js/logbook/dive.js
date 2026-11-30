// The logbook sheet (/dives/<id>): units, inline editing (PATCH /api/dives/<id>), the
// profile chart, the journal, ocean-conditions capture and the mini map.
import { getUnits, unitLabel } from "../units.js";
import { buildProfile, nearestIndex, readout } from "./profile.js";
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

const SVG = "http://www.w3.org/2000/svg";
const chart = document.getElementById("profile-chart");

function drawProfile() {
  if (!samples.length || !chart) return;
  const width = Math.max(320, Math.round(chart.clientWidth || 800));
  const height = Math.round(Math.min(300, Math.max(190, width * 0.33)));
  const margin = { top: 24, right: 46, bottom: 26, left: 46 };
  const p = buildProfile(samples, { width, height, margin, units });
  if (p.empty) { chart.innerHTML = '<p class="profile-empty">No depth samples for this dive.</p>'; return; }
  const { x0, x1, y0, y1 } = p.plot;
  const parts = [];
  for (const b of p.bands) {
    parts.push(`<rect class="pf-band-${b.kind}" x="${b.x0}" y="${y0}" width="${Math.max(1, b.x1 - b.x0)}" height="${y1 - y0}"/>`);
  }
  for (const t of p.yTicks) parts.push(`<line class="pf-grid" x1="${x0}" x2="${x1}" y1="${t.y}" y2="${t.y}"/>`);
  for (const t of p.xTicks) parts.push(`<line class="pf-grid" x1="${t.x}" x2="${t.x}" y1="${y0}" y2="${y1}" opacity=".5"/>`);
  parts.push(`<path class="pf-area" d="${p.depthArea}"/>`, `<path class="pf-depth" d="${p.depthLine}"/>`);
  if (p.tempLine) parts.push(`<path class="pf-temp" d="${p.tempLine}"/>`);

  const axis = [`<g class="pf-axis">`];
  for (const t of p.yTicks) axis.push(`<text x="${x0 - 6}" y="${t.y + 3}" text-anchor="end">${t.label}</text>`);
  axis.push(`<text class="pf-unit" x="${x0 - 6}" y="${y0 - 11}" text-anchor="end">${p.unit}</text>`);
  for (const t of p.xTicks) axis.push(`<text x="${t.x}" y="${y1 + 15}" text-anchor="middle">${t.label}</text>`);
  axis.push(`<text class="pf-unit" x="${x0}" y="${height - 1}" text-anchor="start">min</text>`);
  axis.push(`</g>`);
  if (p.tempTicks.length) {
    axis.push(`<g class="pf-axis pf-temp-axis">`);
    for (const t of p.tempTicks) axis.push(`<text x="${x1 + 6}" y="${t.y + 3}">${t.label}</text>`);
    axis.push(`<text class="pf-unit" x="${x1 + 6}" y="${y0 - 11}">${p.tempUnit}</text></g>`);
  }
  parts.push(...axis);

  const d = p.deepest;
  parts.push(
    `<circle class="pf-max" cx="${d.x}" cy="${d.y}" r="3.5"/>`,
    `<text class="pf-max-label" x="${Math.min(d.x + 7, x1 - 4)}" y="${d.y + 14}" text-anchor="${d.x > x1 - 60 ? "end" : "start"}">${display("depth", d.depth_m, units)}</text>`,
    `<line class="pf-cursor" x1="0" x2="0" y1="${y0}" y2="${y1}" visibility="hidden"/>`,
    `<circle class="pf-dot" r="4" visibility="hidden"/>`,
    `<rect class="pf-hit" x="${x0}" y="${y0}" width="${x1 - x0}" height="${y1 - y0}"/>`,
  );

  const max = display("depth", d.depth_m, units);
  chart.innerHTML =
    `<svg xmlns="${SVG}" viewBox="0 0 ${width} ${height}" role="img" aria-label="Depth profile, maximum ${max}">${parts.join("")}</svg>` +
    `<div class="pf-readout" hidden></div>`;
  wireHover(chart, p);
}

function wireHover(host, p) {
  const svg = host.querySelector("svg"), hit = svg.querySelector(".pf-hit");
  const cursor = svg.querySelector(".pf-cursor"), dot = svg.querySelector(".pf-dot");
  const box = host.querySelector(".pf-readout");
  const t0 = samples[0].t_s, t1 = samples.at(-1).t_s;
  const { x0, x1 } = p.plot;

  const show = (e) => {
    const rect = svg.getBoundingClientRect();
    const mx = ((e.clientX - rect.left) / rect.width) * p.width;
    const t = t0 + ((mx - x0) / (x1 - x0)) * (t1 - t0);
    const s = samples[nearestIndex(samples, t)];
    const sx = p.x(s.t_s);
    cursor.setAttribute("x1", sx); cursor.setAttribute("x2", sx);
    cursor.setAttribute("visibility", "visible");
    if (s.depth_m != null) {
      dot.setAttribute("cx", sx); dot.setAttribute("cy", p.y(s.depth_m));
      dot.setAttribute("visibility", "visible");
    }
    const r = readout(s, units);
    const rows = [["", `${r.time} · ${r.depth}`], ["temp", r.temp], ["NDL", r.ndl], ["tank", r.pressure], ["ppO₂", r.ppo2]];
    box.replaceChildren(...rows.filter(([, v]) => v).map(([k, v], i) => {
      const line = document.createElement("div");
      if (i === 0) { const b = document.createElement("b"); b.textContent = v; line.append(b); }
      else line.textContent = `${k} ${v}`;
      return line;
    }));
    box.hidden = false;
    const px = (sx / p.width) * rect.width;
    box.style.left = `${Math.min(Math.max(px, 70), rect.width - 70)}px`;
  };
  const hide = () => {
    box.hidden = true;
    cursor.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
  };
  hit.addEventListener("pointermove", show);
  hit.addEventListener("pointerdown", show);
  hit.addEventListener("pointerleave", hide);
}

drawProfile();
if (chart && samples.length && "ResizeObserver" in window) {
  let lastWidth = chart.clientWidth;
  new ResizeObserver(() => {
    if (Math.abs(chart.clientWidth - lastWidth) > 8) { lastWidth = chart.clientWidth; drawProfile(); }
  }).observe(chart);
}

// ---------------------------------------------------------------- journal

const journal = document.getElementById("journal");
if (journal) {
  journalEditor(journal, { initial: dive.journal, save: (text) => patchDive({ journal: text }) });
}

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
