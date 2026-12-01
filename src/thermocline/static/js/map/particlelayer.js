// The particle layer: a canvas above the map (below markers and popups) that animates gridded
// surface vectors from GET /api/particles/<field> (wind, global; currents, for the area in
// view), each particle leaving a fading trail coloured by speed (ADRs 0044, 0045). The maths is
// in particles.js.
import { api } from "./api.js";
import { decodeField, particleCount, regionFor, sampleField, speedColor, step, viewTransform } from "./particles.js";
import { createWaterMask } from "./watermask.js";

const MAX_AGE = 100; // frames before a particle is reborn somewhere else
const FADE = 0.95; // the share of the last frame's trails kept each frame
const HALO = "rgba(5, 13, 24, 0.55)"; // a dark edge under each streak, so it shows on light maps too
const REFRESH_MS = 30 * 60 * 1000; // ask again for "now" fields (the server caches per model step)

export function createParticles(map, { onLoaded, onError, onNotice } = {}) {
  const canvas = document.createElement("canvas");
  canvas.className = "particles-canvas";
  map.getCanvasContainer().insertBefore(canvas, map.getCanvas().nextSibling);
  const ctx = canvas.getContext("2d");
  const active = new Map(); // layer id -> {layer, requested, region, field, opacity, particles}
  let size = { w: 0, h: 0 };
  let view = null;
  let moving = false;
  let running = false;

  const water = createWaterMask(map);
  // A new place for a particle; for water-only fields (currents) a few tries at a water pixel.
  const spawn = (p, waterOnly = false) => {
    for (let i = 0; i < 6; i++) {
      Object.assign(p, { x: Math.random() * size.w, y: Math.random() * size.h, age: Math.floor(Math.random() * MAX_AGE) });
      if (!waterOnly || water.isWater(p.x, p.y)) return p;
    }
    return Object.assign(p, { age: MAX_AGE + 1 }); // try again next frame
  };
  const clear = () => ctx.clearRect(0, 0, size.w, size.h);

  function resize() {
    const r = map.getCanvas().getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    size = { w: r.width, h: r.height };
    canvas.width = Math.round(r.width * dpr);
    canvas.height = Math.round(r.height * dpr);
    canvas.style.width = `${r.width}px`;
    canvas.style.height = `${r.height}px`;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    reseed();
  }

  function reseed() {
    const b = map.getBounds();
    view = map.getBearing() === 0 && map.getPitch() === 0
      ? viewTransform({ west: b.getWest(), south: b.getSouth(), east: b.getEast(), north: b.getNorth() }, size.w, size.h)
      : null; // a rotated or tilted view: no particles
    clear();
    const n = particleCount(size.w, size.h);
    for (const a of active.values()) a.particles = Array.from({ length: n }, () => spawn({}, a.layer.water_only));
  }

  function draw(a) {
    const byColor = new Map();
    const waterOnly = a.layer.water_only;
    if (waterOnly && !water.ready) return; // no particles until the coastline is known
    const reborn = (p) => { spawn(p, waterOnly); p.age = 0; };
    for (const p of a.particles) {
      if (p.age++ > MAX_AGE) { reborn(p); continue; }
      const [lng, lat] = view.toLngLat(p.x, p.y);
      const uv = sampleField(a.field, lng, lat);
      if (!uv) { reborn(p); continue; }
      const [nx, ny] = step([p.x, p.y], uv, a.layer.speed);
      if (nx < 0 || ny < 0 || nx > size.w || ny > size.h) { reborn(p); continue; }
      if (waterOnly && !water.isWater(nx, ny)) { reborn(p); continue; } // reached the shore
      const color = speedColor(Math.hypot(uv[0], uv[1]), a.layer.legend);
      if (!byColor.has(color)) byColor.set(color, []);
      byColor.get(color).push(p.x, p.y, nx, ny);
      p.x = nx;
      p.y = ny;
    }
    ctx.globalAlpha = a.opacity;
    ctx.lineCap = "round";
    const stroke = (s) => {
      ctx.beginPath();
      for (let i = 0; i < s.length; i += 4) {
        ctx.moveTo(s[i], s[i + 1]);
        ctx.lineTo(s[i + 2], s[i + 3]);
      }
      ctx.stroke();
    };
    ctx.strokeStyle = HALO;
    ctx.lineWidth = 3;
    for (const s of byColor.values()) stroke(s);
    ctx.lineWidth = 1.5;
    for (const [color, s] of byColor) {
      ctx.strokeStyle = color;
      stroke(s);
    }
    ctx.globalAlpha = 1;
  }

  function tick() {
    if (!active.size) { running = false; clear(); return; }
    requestAnimationFrame(tick);
    if (moving || !view || document.hidden) return;
    ctx.globalCompositeOperation = "destination-in";
    ctx.fillStyle = `rgba(0, 0, 0, ${FADE})`;
    ctx.fillRect(0, 0, size.w, size.h);
    ctx.globalCompositeOperation = "source-over";
    for (const a of active.values()) if (a.field) draw(a);
  }

  function start() {
    if (running || !active.size) return;
    running = true;
    requestAnimationFrame(tick);
  }

  const viewBox = () => {
    const b = map.getBounds();
    return { west: b.getWest(), south: b.getSouth(), east: b.getEast(), north: b.getNorth() };
  };
  const covers = (bbox, v) => bbox && v.west >= bbox[0] && v.south >= bbox[1] && v.east <= bbox[2] && v.north <= bbox[3];

  async function fetchField(a) {
    const url = a.requested;
    const r = await api.get(url);
    if (active.get(a.layer.id) !== a || a.requested !== url) return; // switched off or moved on meanwhile
    if (!r.ok || !r.data?.data) { onError?.(a.layer, r); return; }
    a.field = decodeField(r.data);
    onNotice?.(a.layer, null);
    onLoaded?.(a.layer, r.data);
  }

  // Ask for the field this layer needs now: the whole field, or (regional) the area in view.
  function sync(a, { force = false } = {}) {
    let url = a.layer.url;
    if (a.layer.regional) {
      const v = viewBox();
      if (!force && a.field && covers(a.region, v)) return;
      const { bbox, tooWide } = regionFor(v);
      if (tooWide) { a.field = null; a.region = null; a.requested = null; onNotice?.(a.layer, "zoom in to see them"); return; }
      a.region = bbox;
      url = `${url}${url.includes("?") ? "&" : "?"}bbox=${bbox.join(",")}`;
      if (!a.field || url !== a.requested) onNotice?.(a.layer, "loading…");
    }
    if (!force && url === a.requested) return;
    a.requested = url;
    fetchField(a);
  }

  map.on("movestart", () => { moving = true; clear(); });
  map.on("moveend", () => {
    moving = false;
    reseed();
    for (const a of active.values()) if (a.layer.regional) sync(a);
  });
  map.on("resize", resize);
  resize();
  setInterval(() => {
    for (const a of active.values()) if (a.requested && !a.layer.url.includes("date=")) sync(a, { force: true });
  }, REFRESH_MS);

  return {
    // Show or hide a particle layer from GET /api/layers with its {on, opacity} state.
    update(layer, state) {
      if (!state?.on) {
        active.delete(layer.id);
        onNotice?.(layer, null);
        if (![...active.values()].some((x) => x.layer.water_only)) water.disable();
        return;
      }
      if (layer.water_only) water.enable();
      let a = active.get(layer.id);
      if (!a) {
        a = { layer, requested: null, region: null, field: null, opacity: state.opacity, particles: [] };
        active.set(layer.id, a);
        reseed();
        start();
      }
      const moved = a.layer.url !== layer.url; // another date on the time bar
      a.layer = layer;
      a.opacity = state.opacity;
      if (moved) { a.field = null; a.region = null; }
      sync(a);
    },
    remove(id) {
      active.delete(id);
      if (![...active.values()].some((x) => x.layer.water_only)) water.disable();
    },
  };
}
