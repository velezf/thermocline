// "Ships" layer group: live AIS through the server relay (docs/api.md, owner thermocline.ais).
// The relay watches one area at a time, so the view's bbox is posted on moveend (zoom >= 6)
// and vessels stream in over SSE.
import { maplibregl, pointerOn } from "./mapcore.js";
import { api } from "./api.js";
import { bboxContains, bboxParam, boundsToBbox, padBbox } from "./geo.js";
import { relativeAge } from "./dates.js";
import { knots } from "./format.js";
import { createVesselStore, mergeCollection, mergeVessel, parseVesselEvent, pruneVessels, shipStatusView,
  vesselsToGeoJSON } from "./vessels.js";
import { el, storage, store } from "./ui.js";
import { debounce, escapeHtml, throttle } from "./util.js";

export const SHIPS_MIN_ZOOM = 6;
const MAX_AGE_MS = 20 * 60 * 1000;
const STATUS_POLL_MS = 10_000;

// The pill at the top right of the map: is ship tracking working? Click for the detail.
function showStatus(pill, view, toast) {
  if (!pill) return;
  pill.hidden = !view;
  if (!view) return;
  pill.dataset.tone = view.tone;
  pill.querySelector(".label").textContent = view.label;
  pill.title = view.detail;
  pill.onclick = () => toast?.(view.detail, { tone: view.tone === "warn" ? "warn" : "info", ms: 6000 });
}

export async function createShips(map, { section, controls, notes, pill, toast }) {
  const status = await api.get("/api/ais/status");
  if (!status.ok) {
    notes.set("ships", status.status === 503 ? "Live ships offline (network disabled)." : "Live ships unavailable.");
    showStatus(pill, shipStatusView(null), toast);
    return null;
  }
  section.hidden = false;
  if (!status.data?.enabled) {
    controls.replaceChildren(el("p", { class: "muted small" }, "Add an AISSTREAM_API_KEY to the server's .env to see live ships."));
    showStatus(pill, shipStatusView(status.data), toast);
    return null;
  }

  map.addSource("vessels", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  map.addLayer({
    id: "vessels", type: "symbol", source: "vessels", minzoom: SHIPS_MIN_ZOOM - 1,
    layout: {
      "icon-image": ["case", ["get", "moving"], "vessel-moving", "vessel-still"],
      "icon-rotate": ["get", "rotation"],
      "icon-rotation-alignment": "map",
      "icon-allow-overlap": true,
      "icon-ignore-placement": true,
    },
  }, map.getLayer("sites-halo") ? "sites-halo" : undefined);
  pointerOn(map, ["vessels"]);

  const vessels = createVesselStore();
  const render = throttle(() => map.getSource("vessels")?.setData(vesselsToGeoJSON(vessels)), 1000);
  let on = storage("ships", true);
  let source = null;
  let watched = status.data.bbox ?? null;
  let last = status.data;
  const hint = el("p", { class: "muted small" });

  function updateHint() {
    const view = shipStatusView(last, { on, zoom: map.getZoom(), minZoom: SHIPS_MIN_ZOOM });
    showStatus(pill, view, toast);
    const count = `${vessels.size} vessel${vessels.size === 1 ? "" : "s"} in view area.`;
    hint.textContent = !on ? "" : map.getZoom() < SHIPS_MIN_ZOOM ? "Zoom in to see ships."
      : view && view.tone !== "live" ? `${count} ${view.detail}` : count;
  }

  async function refreshStatus() {
    if (!on || document.visibilityState === "hidden") return;
    const r = await api.get("/api/ais/status");
    last = r.ok ? r.data : null;
    updateHint();
  }

  function openStream() {
    if (source || typeof EventSource === "undefined") return;
    source = new EventSource("/api/ais/stream");
    source.addEventListener("vessel", (e) => {
      const f = parseVesselEvent(e.data);
      if (f && mergeVessel(vessels, f, Date.now())) {
        render();
        updateHint();
      }
    });
    source.onerror = () => notes.set("ships", source?.readyState === EventSource.CLOSED ? "Ship stream closed." : null);
    source.onopen = () => notes.set("ships", null);
  }

  function closeStream() {
    source?.close();
    source = null;
  }

  async function watch() {
    updateHint();
    if (!on || map.getZoom() < SHIPS_MIN_ZOOM) return;
    const view = boundsToBbox(map.getBounds().toArray());
    if (!bboxContains(watched, view)) {
      const r = await api.post("/api/ais/watch", { bbox: padBbox(view, 0.3).map((v) => +v.toFixed(4)) });
      if (!r.ok) {
        notes.set("ships", r.status === 503 ? "Live ships offline (network disabled)."
          : r.status === 409 ? "Live ships are turned off on the server." : "Couldn't move the ship watch area.");
        return;
      }
      // The relay clamps the area (docs/api.md); remember what it actually watches so a
      // pan outside it asks again.
      watched = Array.isArray(r.data?.bbox) ? r.data.bbox : null;
      notes.set("ships", null);
    }
    const r = await api.get("/api/ais/vessels", { bbox: bboxParam(view) });
    if (r.ok && mergeCollection(vessels, r.data, Date.now())) render();
    openStream();
    refreshStatus();
  }

  function setOn(next) {
    on = next;
    store("ships", on);
    map.setLayoutProperty("vessels", "visibility", on ? "visible" : "none");
    if (on) watch();
    else closeStream();
    updateHint();
  }

  controls.replaceChildren(
    el("label", { class: "toggle" },
      el("input", { type: "checkbox", checked: on, onchange: (e) => setOn(e.target.checked) }),
      el("span", { class: "name" }, "Live ships (AIS)")),
    hint);

  map.on("moveend", debounce(watch, 800));
  map.on("zoomend", updateHint);
  setInterval(refreshStatus, STATUS_POLL_MS);
  setInterval(() => {
    if (pruneVessels(vessels, Date.now(), MAX_AGE_MS)) render();
    updateHint();
  }, 60_000);

  map.on("click", "vessels", (e) => {
    const p = e.features?.[0]?.properties;
    if (!p) return;
    new maplibregl.Popup({ className: "tc-popup", offset: 10, maxWidth: "260px" })
      .setLngLat(e.lngLat)
      .setHTML(`<div class="pop-kind">Vessel</div>
        <h3>${escapeHtml(p.name || "Unnamed vessel")}</h3>
        <dl class="pop-facts">
          <dt>Speed</dt><dd>${escapeHtml(knots(p.sog_kn))}</dd>
          <dt>Course</dt><dd>${p.cog_deg != null ? `${Math.round(p.cog_deg)}°` : "—"}</dd>
          <dt>MMSI</dt><dd>${escapeHtml(p.mmsi)}</dd>
          <dt>Seen</dt><dd>${escapeHtml(relativeAge(p.updated) || "—")}</dd>
        </dl>`)
      .addTo(map);
  });

  setOn(on);
  return { setOn };
}
