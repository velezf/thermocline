// Home map `/`: the oceanographer's base map with your dives, places and live ships.
import { getUnits, fmt } from "../units.js";
import { api } from "./api.js";
import { dayOf, formatDay, formatTime } from "./dates.js";
import { parseDeepLink } from "./deeplink.js";
import { coords, diveStats, diveTitle, POI_KINDS, poiKindLabel, poiKindToSiteKind } from "./format.js";
import { geojsonBbox, padBbox } from "./geo.js";
import { addIcons, createMap, fitBbox, maplibregl, mountBasemapChoice, onReady, savedView, saveViewOnMove, WORLD_VIEW } from "./mapcore.js";
import { createOcean } from "./ocean.js";
import { createPoiLayer, createSitesLayer } from "./overlays.js";
import { createShips } from "./ships.js";
import { themeColors } from "./theme.js";
import { createNotes, el, storage, store } from "./ui.js";
import { escapeHtml } from "./util.js";

const $ = (sel) => document.querySelector(sel);
const units = await getUnits();
const t = themeColors();
const notes = createNotes($("#layer-notes"));
// `/?site=&lat=&lon=` (from the logbook sheet) beats the remembered view.
const link = parseDeepLink(location.search);
const view = link?.center ? { center: link.center, zoom: link.zoom } : savedView("view.home");
const map = createMap($("#map"), view ?? WORLD_VIEW);
saveViewOnMove(map, "view.home");
mountBasemapChoice(map, $("#basemap-choice"));
setupPanelToggle();

onReady(map, () => {
  addIcons(map, t);
  const pois = setupPlaces();
  const sites = setupDives(pois);
  const ocean = createOcean(map, { section: section("ocean"), list: $("#ocean-layers"), timeBar: $("#time-bar"), notes });
  const panel = setupSitePanel(sites, ocean);
  ocean.load();
  createShips(map, { section: section("ships"), controls: $("#ship-controls"), notes });
  sites.refresh().then((r) => {
    if (link?.siteId != null) {
      const feature = r.ok ? sites.find(link.siteId) : null;
      if (feature) {
        if (!link.center) map.jumpTo({ center: feature.geometry.coordinates, zoom: link.zoom });
        panel.open(feature);
      }
      return;
    }
    if (!view && r.ok) {
      const box = geojsonBbox(r.data);
      if (box) fitBbox(map, padBbox(box, 0.2), { maxZoom: 9, duration: 2200 });
    }
  });
  pois.load();
  loadBadge();
  window.thermocline = { map, sites, pois, ocean, panel }; // handy from the console
});

function section(name) {
  return document.querySelector(`.layer-group[data-group="${name}"]`);
}

function setupPanelToggle() {
  const panel = $("#layer-panel");
  const btn = panel.querySelector(".panel-toggle");
  const set = (open) => {
    panel.classList.toggle("collapsed", !open);
    btn.setAttribute("aria-expanded", String(open));
    store("layerPanelOpen", open);
  };
  set(storage("layerPanelOpen", window.innerWidth > 700));
  btn.addEventListener("click", () => set(panel.classList.contains("collapsed")));
}

// --- Places: wrecks, dive spots, dive shops ---
let takenPoiIds = new Set();

function setupPlaces() {
  const sec = section("places");
  const body = $("#poi-kinds");
  const status = el("p", { class: "muted small" });
  const pois = createPoiLayer(map, {
    onClick: (f) => poiPopup(f),
    onStatus: (s) => {
      if (s.state === "error" && s.permanent) {
        sec.hidden = true;
        notes.set("pois", s.status === 503 ? "Places offline (network disabled)." : "Places unavailable.");
        return;
      }
      sec.hidden = false;
      notes.set("pois", null);
      status.textContent = s.state === "zoom" ? "Zoom in to see places."
        : s.state === "error" ? "Couldn't load places; will retry."
        : s.capped ? "Showing the first 2000; zoom in for more." : s.count ? `${s.count} in this area.` : "None stored here yet.";
    },
  });
  const enabled = new Set(storage("poiKinds", pois.kinds));
  pois.setKinds([...enabled]);
  body.replaceChildren(
    el("div", { class: "kind-toggles" }, Object.entries(POI_KINDS).map(([kind, meta]) =>
      el("label", { class: "kind-chip", dataset: { kind } },
        el("input", { type: "checkbox", checked: enabled.has(kind), onchange: (e) => {
          if (e.target.checked) enabled.add(kind);
          else enabled.delete(kind);
          store("poiKinds", [...enabled]);
          pois.setKinds([...enabled]);
        } }),
        el("span", { class: "swatch", style: `background: var(${meta.color})` }),
        meta.plural))),
    status);
  return pois;
}

function poiPopup(feature) {
  const p = feature.properties;
  const [lon, lat] = feature.geometry.coordinates;
  const popup = new maplibregl.Popup({ className: "tc-popup", offset: 12, maxWidth: "300px" }).setLngLat([lon, lat]);
  const taken = takenPoiIds.has(p.id);
  const btn = el("button", { type: "button", class: "btn btn-wish", disabled: taken }, taken ? "On your map" : "Want to dive");
  const err = el("p", { class: "pop-error", hidden: true });
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    btn.textContent = "Saving…";
    const r = await api.post("/api/sites", { name: p.name || poiKindLabel(p.kind), lat, lon,
      kind: poiKindToSiteKind(p.kind), wishlist: true, poi_id: p.id });
    if (r.ok) {
      btn.textContent = "On your wishlist";
      takenPoiIds.add(p.id);
      window.thermocline?.sites.refresh();
    } else {
      btn.disabled = false;
      btn.textContent = "Want to dive";
      err.textContent = r.error;
      err.hidden = false;
    }
  });
  const desc = (p.description || "").length > 180 ? `${p.description.slice(0, 177)}…` : p.description;
  popup.setDOMContent(el("div", {},
    el("div", { class: "pop-kind", dataset: { kind: p.kind } }, poiKindLabel(p.kind)),
    el("h3", {}, p.name || "Unnamed"),
    el("dl", { class: "pop-facts" },
      p.depth_m != null ? [el("dt", {}, "Depth"), el("dd", {}, fmt.depth(p.depth_m, units))] : null,
      el("dt", {}, "Where"), el("dd", {}, coords(lat, lon))),
    desc ? el("p", { class: "pop-desc" }, desc) : null,
    el("div", { class: "pop-actions" }, btn,
      p.url ? el("a", { href: p.url, target: "_blank", rel: "noopener", class: "pop-link" }, `Source: ${p.source}`)
        : el("span", { class: "pop-link muted" }, `Source: ${p.source ?? "unknown"}`)),
    err)).addTo(map);
}

// --- My dives ---
function setupDives(pois) {
  const sec = section("dives");
  const body = $("#dive-controls");
  const panel = { open: null };
  const sites = createSitesLayer(map, t, { onClick: (f) => panel.open?.(f) });
  const prefs = storage("diveLayers", { dived: true, wishlist: true });
  const summary = el("p", { class: "muted small" });
  const toggle = (key, label, color) => el("label", { class: "kind-chip" },
    el("input", { type: "checkbox", checked: prefs[key], onchange: (e) => {
      prefs[key] = e.target.checked;
      store("diveLayers", prefs);
      sites.filter(prefs);
    } }),
    el("span", { class: "swatch round", style: `background: var(${color})` }), label);
  body.replaceChildren(el("div", { class: "kind-toggles" },
    toggle("dived", "Dived", "--accent"), toggle("wishlist", "Wishlist", "--wish")), summary);
  sites.filter(prefs);

  const refresh = sites.refresh.bind(sites);
  sites.refresh = async () => {
    const [r, list] = await Promise.all([refresh(), api.get("/api/sites")]);
    if (list.ok && Array.isArray(list.data)) {
      takenPoiIds = new Set(list.data.map((s) => s.poi_id).filter((x) => x != null));
      pois.hideIds(takenPoiIds);
    }
    if (!r.ok) {
      sec.hidden = true;
      notes.set("dives", "Your sites couldn't be loaded.");
      return r;
    }
    sec.hidden = false;
    notes.set("dives", null);
    const feats = r.data.features;
    const dived = feats.filter((f) => f.properties.dive_count > 0);
    const dives = dived.reduce((n, f) => n + f.properties.dive_count, 0);
    summary.textContent = feats.length
      ? `${dived.length} site${dived.length === 1 ? "" : "s"} · ${dives} dive${dives === 1 ? "" : "s"} · ${feats.length - dived.length} on the wishlist`
      : "No sites yet. Place your dives from the inbox.";
    return r;
  };
  sites.panel = panel;
  return sites;
}

// --- Site side panel ---
function setupSitePanel(sites, ocean) {
  const node = $("#site-panel");
  let current = null;

  function close() {
    node.hidden = true;
    current = null;
    sites.select(null);
    ocean.setDiveDay(null);
  }

  async function open(feature) {
    const p = feature.properties;
    current = p.id;
    sites.select(p.id);
    const [lon, lat] = feature.geometry.coordinates;
    const list = el("ol", { class: "dive-list" }, el("li", { class: "muted" }, "Loading dives…"));
    node.replaceChildren(
      el("button", { type: "button", class: "icon-btn close", "aria-label": "Close", onclick: close }, "×"),
      el("div", { class: "pop-kind" }, p.wishlist && !p.dive_count ? "Wishlist" : p.kind || "Site"),
      el("h2", {}, p.name),
      el("p", { class: "muted small" }, coords(lat, lon),
        p.last_dived ? ` · last dived ${formatDay(dayOf(p.last_dived))}` : ""),
      list);
    node.hidden = false;
    if (map.getZoom() < 8) map.flyTo({ center: [lon, lat], zoom: 10, duration: 1800, essential: true, padding: { right: 340 } });

    const r = await api.get("/api/dives", { site_id: p.id });
    if (current !== p.id) return;
    if (!r.ok || !Array.isArray(r.data)) {
      list.replaceChildren(el("li", { class: "muted" }, "Dives unavailable."));
      return;
    }
    if (!r.data.length) {
      list.replaceChildren(el("li", { class: "muted" }, p.wishlist ? "Not dived yet. It's on your wishlist." : "No dives here yet."));
      ocean.setDiveDay(null);
      return;
    }
    const rows = r.data.map((d) => {
      const li = el("li", { class: "dive-row", tabindex: "0", dataset: { day: dayOf(d.start_local) } },
        el("a", { href: `/dives/${d.id}`, class: "dive-title" }, diveTitle(d)),
        el("span", { class: "dive-when" }, `${formatDay(dayOf(d.start_local))} ${formatTime(d.start_local)}`),
        el("span", { class: "dive-stats" }, diveStats(d, units)));
      const pick = () => {
        for (const x of rows) x.classList.toggle("selected", x === li);
        ocean.setDiveDay(li.dataset.day);
      };
      li.addEventListener("click", (e) => { if (!e.target.closest("a")) pick(); });
      li.addEventListener("keydown", (e) => { if (e.key === "Enter") pick(); });
      return li;
    });
    list.replaceChildren(...rows);
    rows[0].click(); // newest dive selected: "That dive's day" is one click away
  }

  sites.panel.open = open;
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !node.hidden) close(); });
  return { open, close };
}

// --- "N dives need a site" ---
async function loadBadge() {
  const r = await api.get("/api/dives/inbox");
  const badge = $("#inbox-badge");
  const n = r.ok && Array.isArray(r.data) ? r.data.length : 0;
  badge.hidden = n === 0;
  badge.innerHTML = `<span class="dot"></span>${escapeHtml(n)} dive${n === 1 ? "" : "s"} need${n === 1 ? "s" : ""} a site`;
}
