// MapLibre setup shared by the map and inbox pages: basemaps, controls, icons, saved view.
import * as maplibregl from "maplibre-gl";
import { BASEMAPS, baseStyle, basemapVisibility, installGapProtocol, normalizeBasemap } from "./basemaps.js";
import { el, storage, store } from "./ui.js";

export { maplibregl };

export const WORLD_VIEW = { center: [-40, 20], zoom: 1.6 };

export function createMap(container, view = WORLD_VIEW, { units } = {}) {
  installGapProtocol(maplibregl); // ocean tiles missing inland load as transparent
  const map = new maplibregl.Map({
    container,
    style: baseStyle(currentBasemap(), { units }), // units: chart soundings (ADR 0027)
    center: view.center,
    zoom: view.zoom,
    attributionControl: { compact: true },
    maxPitch: 0,
    dragRotate: false,
    renderWorldCopies: true,
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
  map.addControl(new maplibregl.ScaleControl({ unit: "nautical" }), "bottom-right");
  return map;
}

// Runs fn once the style is usable. MapLibre's "load" waits for every source's first tiles,
// and in testing (6.20, headless Chrome) it never fired when a whole basemap source failed
// (offline, 404, blocked CORS), so also accept a loaded style, checked on a short timer.
export function onReady(map, fn) {
  let done = false;
  let timer = null;
  const go = () => {
    if (done) return;
    done = true;
    clearInterval(timer);
    fn();
    map.triggerRepaint();
  };
  map.once("load", go);
  timer = setInterval(() => { if (map.isStyleLoaded()) go(); }, 250);
}

export function currentBasemap() {
  return normalizeBasemap(storage("basemap", "ocean"));
}

export function applyBasemap(map, key) {
  for (const [id, vis] of Object.entries(basemapVisibility(key))) {
    if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", vis);
  }
}

// Segmented "Ocean | Streets | Satellite | GEBCO" control, one button per BASEMAPS entry.
export function mountBasemapChoice(map, container) {
  const chosen = currentBasemap();
  const buttons = Object.entries(BASEMAPS).map(([key, def]) =>
    el("button", { type: "button", role: "radio", "aria-checked": String(key === chosen), dataset: { key },
      onclick: () => {
        applyBasemap(map, key);
        store("basemap", key);
        for (const b of buttons) b.setAttribute("aria-checked", String(b.dataset.key === key));
      }, title: def.title }, def.label));
  container.replaceChildren(...buttons);
}

export function saveViewOnMove(map, key) {
  map.on("moveend", () => {
    const c = map.getCenter();
    store(key, { center: [+c.lng.toFixed(5), +c.lat.toFixed(5)], zoom: +map.getZoom().toFixed(2) });
  });
}

export function savedView(key) {
  const v = storage(key, null);
  return v && Array.isArray(v.center) && Number.isFinite(v.zoom) ? v : null;
}

export function fitBbox(map, [w, s, e, n], opts = {}) {
  map.fitBounds([[w, s], [e, n]], { padding: 60, maxZoom: 12, duration: 1400, ...opts });
}

// --- Icons, drawn once on a canvas in theme colours (no sprite sheet, no glyph server). ---
const PX = 2; // device pixel ratio the icons are drawn at

function canvasIcon(size, draw) {
  const c = document.createElement("canvas");
  c.width = c.height = size * PX;
  const ctx = c.getContext("2d");
  ctx.scale(PX, PX);
  draw(ctx, size);
  return ctx.getImageData(0, 0, c.width, c.height);
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
}

export function addIcons(map, t) {
  const icons = {
    // Diver-down flag: red with a white diagonal.
    "poi-divespot": canvasIcon(22, (ctx) => {
      roundRect(ctx, 3, 5, 16, 12, 2);
      ctx.fillStyle = t.danger; ctx.fill();
      ctx.lineWidth = 1.5; ctx.strokeStyle = t.abyss; ctx.stroke();
      ctx.save(); ctx.clip();
      ctx.beginPath(); ctx.moveTo(3, 5); ctx.lineTo(19, 17);
      ctx.lineWidth = 3.5; ctx.strokeStyle = t.foam; ctx.stroke();
      ctx.restore();
    }),
    // Wreck: hull and mast on a dark disc.
    "poi-wreck": canvasIcon(22, (ctx) => {
      ctx.beginPath(); ctx.arc(11, 11, 9, 0, Math.PI * 2);
      ctx.fillStyle = t.deep; ctx.fill(); ctx.lineWidth = 1.5; ctx.strokeStyle = t.foam; ctx.stroke();
      ctx.beginPath(); ctx.moveTo(5, 12); ctx.lineTo(17, 12); ctx.lineTo(15, 15.5); ctx.lineTo(7, 15.5); ctx.closePath();
      ctx.fillStyle = t.foam; ctx.fill();
      ctx.beginPath(); ctx.moveTo(10.5, 12); ctx.lineTo(13, 6); ctx.lineWidth = 1.4; ctx.stroke();
    }),
    // Dive shop: little house on a blue tile.
    "poi-dive_shop": canvasIcon(20, (ctx) => {
      roundRect(ctx, 2, 2, 16, 16, 4);
      ctx.fillStyle = t.shallow; ctx.fill(); ctx.lineWidth = 1.2; ctx.strokeStyle = t.foam; ctx.stroke();
      ctx.beginPath(); ctx.moveTo(5, 10); ctx.lineTo(10, 5.5); ctx.lineTo(15, 10); ctx.lineTo(15, 15); ctx.lineTo(5, 15); ctx.closePath();
      ctx.fillStyle = t.foam; ctx.fill();
    }),
    // Obstruction: chart-style diamond.
    "poi-obstruction": canvasIcon(18, (ctx) => {
      ctx.beginPath(); ctx.moveTo(9, 2); ctx.lineTo(16, 9); ctx.lineTo(9, 16); ctx.lineTo(2, 9); ctx.closePath();
      ctx.fillStyle = t.muted; ctx.fill(); ctx.lineWidth = 1.2; ctx.strokeStyle = t.abyss; ctx.stroke();
      ctx.beginPath(); ctx.moveTo(9, 6); ctx.lineTo(9, 12); ctx.moveTo(6, 9); ctx.lineTo(12, 9); ctx.stroke();
    }),
    // Vessel under way: arrowhead pointing north, rotated by course on the map.
    "vessel-moving": canvasIcon(18, (ctx) => {
      ctx.beginPath(); ctx.moveTo(9, 1.5); ctx.lineTo(15, 16); ctx.lineTo(9, 12.5); ctx.lineTo(3, 16); ctx.closePath();
      ctx.fillStyle = t.foam; ctx.fill(); ctx.lineWidth = 1.2; ctx.strokeStyle = t.abyss; ctx.stroke();
    }),
    "vessel-still": canvasIcon(12, (ctx) => {
      ctx.beginPath(); ctx.arc(6, 6, 3.5, 0, Math.PI * 2);
      ctx.fillStyle = t.muted; ctx.fill(); ctx.lineWidth = 1.2; ctx.strokeStyle = t.abyss; ctx.stroke();
    }),
  };
  for (const [name, data] of Object.entries(icons)) {
    if (!map.hasImage(name)) map.addImage(name, data, { pixelRatio: PX });
  }
}

export function pointerOn(map, layerIds) {
  for (const id of layerIds) {
    map.on("mouseenter", id, () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", id, () => { map.getCanvas().style.cursor = ""; });
  }
}
