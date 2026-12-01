// "Ocean" layer group (GET /api/layers?date=) and the time bar that drives its date. Raster
// layers are map sources; "particles" layers (wind) animate on the particle canvas (ADR 0044).
import { api } from "./api.js";
import { addDays, clampDay, daysBetween, formatDay, isoDate } from "./dates.js";
import { anyTimed, groupLayers, layerId, layerSpec, layerStamp, legendGradient, legendLabels, reconcileState, sourceSpec } from "./layers.js";
import { rasterAnchor } from "./layerorder.js";
import { createParticles } from "./particlelayer.js";
import { fieldTimeLabel } from "./particles.js";
import { el, storage, store } from "./ui.js";
import { debounce } from "./util.js";

export function createOcean(map, { section, list, timeBar, notes, units = "metric" }) {
  let state = storage("ocean", {});
  let layers = [];
  let date = null; // null = latest available
  let onDate = null;
  const times = {}; // particle layer id -> the valid time of the field on show
  const particles = createParticles(map, {
    onLoaded: (layer, field) => {
      times[layer.id] = field.time;
      const stamp = list.querySelector(`[data-stamp="${layer.id}"]`);
      if (stamp) stamp.textContent = fieldTimeLabel(field.time);
      notes.set(`particles-${layer.id}`, null);
    },
    onError: (layer, r) => notes.set(`particles-${layer.id}`,
      `${layer.name}: ${r.status === 503 ? "offline (network disabled)" : r.error || "unavailable"}.`),
    onNotice: (layer, text) => notes.set(`particles-${layer.id}`, text ? `${layer.name}: ${text}` : null),
  });

  function apply(next) {
    const keep = new Set(next.map((l) => l.id));
    for (const old of layers) {
      if (keep.has(old.id)) continue;
      if (old.type === "particles") { particles.remove(old.id); continue; }
      if (map.getLayer(layerId(old.id))) map.removeLayer(layerId(old.id));
      if (map.getSource(layerId(old.id))) map.removeSource(layerId(old.id));
    }
    state = reconcileState(state, next);
    for (const layer of next) {
      if (layer.type === "particles") { particles.update(layer, state[layer.id]); continue; }
      const id = layerId(layer.id);
      const src = map.getSource(id);
      if (src && typeof src.setTiles === "function") src.setTiles(layer.tiles);
      else if (!src) map.addSource(id, sourceSpec(layer));
      if (!map.getLayer(id)) map.addLayer(layerSpec(layer, state[layer.id]), rasterAnchor(map)); // under reef zones and POIs
    }
    layers = next;
    render();
  }

  function setLayerState(id, patch) {
    state[id] = { ...state[id], ...patch };
    store("ocean", state);
    const layer = layers.find((l) => l.id === id);
    if (layer?.type === "particles") { particles.update(layer, state[id]); return; }
    const lid = layerId(id);
    if (!map.getLayer(lid)) return;
    map.setLayoutProperty(lid, "visibility", state[id].on ? "visible" : "none");
    map.setPaintProperty(lid, "raster-opacity", state[id].opacity);
  }

  function render() {
    const blocks = groupLayers(layers).map(({ group, layers: ls }) => el("div", { class: "subgroup" },
      groupLayers(layers).length > 1 ? el("h4", {}, group) : null,
      ls.map((layer) => {
        const s = state[layer.id];
        const legend = legendGradient(layer.legend);
        const labels = layer.legend ? legendLabels(layer.legend, units) : null;
        const opacity = el("input", { type: "range", min: "0", max: "1", step: "0.05", value: String(s.opacity),
          class: "opacity", "aria-label": `${layer.name} opacity`, disabled: !s.on,
          oninput: (e) => setLayerState(layer.id, { opacity: Number(e.target.value) }) });
        return el("div", { class: "layer-row" },
          el("label", { class: "toggle" },
            el("input", { type: "checkbox", checked: s.on, onchange: (e) => {
              setLayerState(layer.id, { on: e.target.checked });
              opacity.disabled = !e.target.checked;
            } }),
            el("span", { class: "name" }, layer.name),
            layer.type === "particles"
              ? el("span", { class: "stamp", dataset: { stamp: layer.id } }, times[layer.id] ? fieldTimeLabel(times[layer.id]) : layer.date)
              : layer.date && layer.time ? el("span", { class: "stamp" }, layerStamp(layer)) : null),
          opacity,
          legend ? el("div", { class: "legend" },
            el("span", { class: "ramp", style: `background:${legend}` }),
            el("span", { class: "ends" }, el("span", {}, labels.min), el("span", {}, labels.max))) : null);
      })));
    list.replaceChildren(...blocks);
  }

  // --- time bar ---
  const today = isoDate(new Date());
  const range = timeBar.querySelector("#time-range");
  const picker = timeBar.querySelector("#time-date");
  const latestBtn = timeBar.querySelector("#time-today");
  const diveDayBtn = timeBar.querySelector("#time-dive-day");
  let minDay = addDays(today, -365);
  let diveDay = null;

  function syncTimeBar() {
    const shown = date ?? layers.find((l) => l.time)?.date ?? today;
    range.max = String(daysBetween(minDay, today));
    range.value = String(daysBetween(minDay, clampDay(shown, minDay, today)));
    picker.max = today;
    picker.value = shown;
    range.setAttribute("aria-valuetext", formatDay(shown));
    latestBtn.setAttribute("aria-pressed", String(date === null));
    diveDayBtn.hidden = !diveDay;
    diveDayBtn.classList.toggle("active", diveDay != null && date === diveDay);
  }

  async function load() {
    const r = await api.get("/api/layers", date ? { date } : {});
    if (!r.ok || !Array.isArray(r.data)) {
      if (layers.length === 0) {
        section.hidden = true;
        timeBar.hidden = true;
        notes.set("ocean", r.status === 503 ? "Ocean layers offline (network disabled)." : "Ocean layers unavailable.");
      } else {
        notes.set("ocean", `No ocean layers for ${formatDay(date)}.`);
      }
      return r;
    }
    notes.set("ocean", null);
    section.hidden = r.data.length === 0;
    apply(r.data);
    timeBar.hidden = !anyTimed(r.data);
    syncTimeBar();
    return r;
  }

  const loadSoon = debounce(load, 300);

  function setDate(next, { now = false } = {}) {
    date = next == null ? null : clampDay(next, "1981-01-01", today);
    if (date && date < minDay) minDay = date;
    syncTimeBar();
    onDate?.(date);
    if (now) load();
    else loadSoon();
  }

  range.addEventListener("input", () => setDate(addDays(minDay, Number(range.value))));
  picker.addEventListener("change", () => picker.value && setDate(picker.value, { now: true }));
  latestBtn.addEventListener("click", () => setDate(null, { now: true }));
  diveDayBtn.addEventListener("click", () => diveDay && setDate(diveDay, { now: true }));
  for (const b of timeBar.querySelectorAll("[data-step]")) {
    b.addEventListener("click", () => {
      const base = date ?? picker.value ?? today;
      setDate(addDays(base, Number(b.dataset.step)));
    });
  }

  return {
    load,
    setDate,
    setDiveDay(day) {
      diveDay = day;
      if (day && day < minDay) minDay = addDays(day, -30);
      syncTimeBar();
    },
    onDateChange(fn) { onDate = fn; },
    // The ids of the layers that are on (for Open in Windy).
    onIds: () => layers.filter((l) => state[l.id]?.on).map((l) => l.id),
  };
}
