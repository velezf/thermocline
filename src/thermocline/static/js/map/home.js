// Home map `/`: the oceanographer's base map with your dives, places and live ships.
import { getUnits, fmt } from "../units.js";
import { api } from "./api.js";
import { dayOf, formatDay, formatTime } from "./dates.js";
import { parseDeepLink, windyOverlay, windyUrl } from "./deeplink.js";
import { coords, diveStats, diveTitle, POI_KINDS, poiCanBeASite, poiKindLabel, poiKindToSiteKind, SITE_KINDS } from "./format.js";
import { geojsonBbox, padBbox } from "./geo.js";
import { addIcons, createMap, fitBbox, maplibregl, mountBasemapChoice, onReady, savedView, saveViewOnMove, WORLD_VIEW } from "./mapcore.js";
import { createOcean } from "./ocean.js";
import { createPoiLayer, createSitesLayer } from "./overlays.js";
import { createReefZones, REEF_MINZOOM, reefLegend } from "./reefs.js";
import { outlookStrip } from "./outlook.js";
import { createShips } from "./ships.js";
import { deleteQuestion, newSiteBody, NOT_YOURS, siteChanges } from "./siteedit.js";
import { themeColors } from "./theme.js";
import { createNotes, createToast, el, storage, store } from "./ui.js";
import { wireFindSpots } from "./findspots.js";
import { hiddenKindsNote } from "./placing.js";
import { escapeHtml, toggleKey } from "./util.js";

const $ = (sel) => document.querySelector(sel);
const units = await getUnits();
const t = themeColors();
const notes = createNotes($("#layer-notes"));
const toast = createToast($("#toast"));
// `/?site=&lat=&lon=` (from the logbook sheet) beats the remembered view.
const link = parseDeepLink(location.search);
const view = link?.center ? { center: link.center, zoom: link.zoom } : savedView("view.home");
const map = createMap($("#map"), view ?? WORLD_VIEW, { units });
saveViewOnMove(map, "view.home");
mountBasemapChoice(map, $("#basemap-choice"));
setupPanelToggle();
setupGroupToggles();

onReady(map, () => {
  addIcons(map, t);
  const pois = setupPlaces();
  const sites = setupDives(pois);
  setupReefs(); // after POIs/sites (it goes below them), before ocean rasters (they go below it)
  const ocean = createOcean(map, { section: section("ocean"), list: $("#ocean-layers"), timeBar: $("#time-bar"), notes, units });
  const panel = setupSitePanel(sites, ocean);
  ocean.load();
  createShips(map, { section: section("ships"), controls: $("#ship-controls"), notes, pill: $("#ship-status"), toast });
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
  setupWindyLink(ocean);
  window.thermocline = { map, sites, pois, ocean, panel }; // handy from the console
});

// --- Open in Windy: the same place and zoom on windy.com, with its matching layer ---
function setupWindyLink(ocean) {
  const windy = $("#open-windy");
  const update = () => {
    const c = map.getCenter();
    windy.href = windyUrl({ lat: c.lat, lon: c.lng, zoom: map.getZoom() }, windyOverlay(ocean.onIds()));
  };
  map.on("moveend", update);
  windy.addEventListener("click", update); // runs before the browser follows the link
  windy.hidden = false;
  update();
}

// --- Reef zones (Allen Coral Atlas) ---
function setupReefs() {
  const reefs = createReefZones(map, { visible: storage("reefZones", true) });
  const hint = el("p", { class: "muted small" });
  const legend = el("div", { class: "reef-legend", hidden: !reefs.visible },
    reefLegend().map(({ label, color }) => el("span", { class: "reef-key" },
      el("span", { class: "swatch", style: `background: ${color}` }), label)));
  const box = el("input", { type: "checkbox", checked: reefs.visible, onchange: (e) => {
    reefs.setVisible(e.target.checked);
    store("reefZones", e.target.checked);
    legend.hidden = !e.target.checked;
  } });
  const showHint = () => {
    hint.textContent = map.getZoom() < REEF_MINZOOM
      ? `Zoom in past ${REEF_MINZOOM} to see reef zones.`
      : "Tropical reefs mapped at 5 m (Allen Coral Atlas).";
  };
  $("#reef-controls").replaceChildren(
    el("label", { class: "toggle" }, box, el("span", { class: "name" }, "Reef zones")), hint, legend);
  map.on("zoomend", showHint);
  showHint();
  return reefs;
}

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

// Each section of the layer panel collapses from its heading; closed ones are remembered.
function setupGroupToggles() {
  let closed = storage("layerGroupsCollapsed", []);
  for (const sec of document.querySelectorAll(".layer-group")) {
    const name = sec.dataset.group;
    const btn = sec.querySelector(".group-toggle");
    const show = () => {
      const open = !closed.includes(name);
      sec.classList.toggle("collapsed", !open);
      btn.setAttribute("aria-expanded", String(open));
    };
    btn.addEventListener("click", () => {
      closed = toggleKey(closed, name);
      store("layerGroupsCollapsed", closed);
      show();
    });
    show();
  }
}

// --- Places: wrecks, dive spots, dive shops ---
let takenPoiIds = new Set();
let siteRows = new Map(); // id -> Site (GET /api/sites), for the edit form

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
  // Look up named dive spots in this view (OpenStreetMap, NOAA, Wikidata, TheDiveAPI), ADR 0041.
  const find = el("button", { type: "button", class: "chip find-spots-inline",
    title: "Look up dive spots, wrecks and dive shops in this view (at most 4° across) and keep them" }, "Find dive spots here");
  wireFindSpots(find, { map, toast, after: () => pois.reload(), hiddenNote: () => hiddenKindsNote(pois.kinds) });
  body.replaceChildren(
    find,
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
    el("div", { class: "pop-actions" }, poiCanBeASite(p.kind) ? btn : null,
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
  const addBtn = el("button", { type: "button", class: "chip add-site" }, "+ Add a site");
  body.replaceChildren(el("div", { class: "kind-toggles" },
    toggle("dived", "Dived", "--accent"), toggle("wishlist", "Wishlist", "--wish")), summary, addBtn);
  sites.filter(prefs);
  setupAddSite(sites, addBtn);

  const refresh = sites.refresh.bind(sites);
  sites.refresh = async () => {
    const [r, list] = await Promise.all([refresh(), api.get("/api/sites")]);
    if (list.ok && Array.isArray(list.data)) {
      takenPoiIds = new Set(list.data.map((s) => s.poi_id).filter((x) => x != null));
      siteRows = new Map(list.data.map((s) => [s.id, s]));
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

// --- "+ Add a site": next click on open water drops a pin with a name/kind form ---
const capitalize = (k) => k[0].toUpperCase() + k.slice(1);
const kindSelect = (selected) => el("select", { class: "field", "aria-label": "Kind" },
  SITE_KINDS.map((k) => el("option", { value: k, selected: k === selected }, capitalize(k))));

function setupAddSite(sites, button) {
  let mode = null; // {marker, popup} while adding

  function stop() {
    mode?.marker?.remove();
    mode?.popup?.remove();
    mode = null;
    button.classList.remove("active");
    map.getCanvas().style.cursor = "";
    notes.set("add-site", null);
  }

  function start() {
    if (mode) return stop();
    mode = {};
    button.classList.add("active");
    map.getCanvas().style.cursor = "crosshair";
    notes.set("add-site", "Click the map where the site is (Esc cancels).");
  }

  function drop(lngLat) {
    const name = el("input", { type: "text", class: "field", placeholder: "Name this site", "aria-label": "Site name", maxlength: "120" });
    const kind = kindSelect("reef");
    const wish = el("input", { type: "checkbox", checked: true });
    // shared by default, so friends diving the same place log the same site (ADR 0055)
    const keep = el("input", { type: "checkbox" });
    const where = el("p", { class: "muted small" }, coords(lngLat.lat, lngLat.lng));
    const status = el("p", { class: "pop-status", hidden: true });
    const form = el("form", { class: "drop-form" },
      el("div", { class: "pop-kind" }, "New site"), name, kind,
      el("label", { class: "check" }, wish, " On my wishlist"),
      el("label", { class: "check", title: "Only you will see it" }, keep, " Keep it private"), where, status,
      el("div", { class: "pop-actions" },
        el("button", { type: "submit", class: "btn btn-accent" }, "Save site"),
        el("button", { type: "button", class: "btn", onclick: stop }, "Cancel")));
    const marker = new maplibregl.Marker({ draggable: true, color: t.wish }).setLngLat(lngLat).addTo(map);
    const popup = new maplibregl.Popup({ className: "tc-popup", offset: 36, closeOnClick: false, closeButton: false, maxWidth: "300px" })
      .setLngLat(lngLat).setDOMContent(form).addTo(map);
    Object.assign(mode, { marker, popup });
    let touched = false;
    name.addEventListener("input", () => { touched = name.value.trim() !== ""; });
    const lookup = async () => {
      const ll = marker.getLngLat();
      popup.setLngLat(ll);
      where.textContent = coords(ll.lat, ll.lng);
      if (touched) return;
      const r = await api.get("/api/reverse", { lat: ll.lat.toFixed(6), lon: ll.lng.toFixed(6) });
      if (!touched && r.ok && r.data?.name) name.value = r.data.name;
    };
    marker.on("drag", () => popup.setLngLat(marker.getLngLat()));
    marker.on("dragend", lookup);
    lookup();
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const ll = marker.getLngLat();
      let body;
      try {
        body = newSiteBody({ name: name.value, lat: ll.lat, lon: ll.lng, kind: kind.value, wishlist: wish.checked,
          keepPrivate: keep.checked });
      } catch (err) {
        Object.assign(status, { textContent: err.message, hidden: false });
        status.dataset.tone = "error";
        return;
      }
      const r = await api.post("/api/sites", body);
      if (!r.ok) {
        Object.assign(status, { textContent: r.error, hidden: false });
        status.dataset.tone = "error";
        return;
      }
      stop();
      await sites.refresh();
      const feature = sites.find(r.data.id);
      if (feature) sites.panel.open?.(feature);
    });
    setTimeout(() => name.focus({ preventScroll: true }), 50);
  }

  button.addEventListener("click", start);
  map.on("click", (e) => {
    if (!mode || mode.marker) return;
    const layers = ["sites", "pois"].filter((id) => map.getLayer(id));
    if (map.queryRenderedFeatures(e.point, { layers }).length) return;
    drop(e.lngLat);
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && mode) stop(); });
}

// --- Site side panel ---
function setupSitePanel(sites, ocean) {
  const node = $("#site-panel");
  let current = null;
  let endEdit = null; // removes the move marker of an open edit form

  function close() {
    endEdit?.();
    node.hidden = true;
    current = null;
    sites.select(null);
    ocean.setDiveDay(null);
  }

  async function reopen(id) {
    await sites.refresh();
    const feature = sites.find(id);
    if (feature) open(feature);
    else close();
  }

  // Rename, re-kind, wishlist, notes, move (drag a pin) or delete the site.
  function edit(feature) {
    const p = feature.properties;
    const [lon0, lat0] = feature.geometry.coordinates;
    const row = siteRows.get(p.id) ?? { ...p, notes: "", lat: lat0, lon: lon0 };
    let pos = { lat: row.lat, lon: row.lon };
    let marker = null;
    endEdit = () => { marker?.remove(); marker = null; endEdit = null; };

    const name = el("input", { type: "text", class: "field", value: row.name, "aria-label": "Site name", maxlength: "120" });
    const kind = kindSelect(row.kind);
    const wish = el("input", { type: "checkbox", checked: Boolean(row.wishlist) });
    const notesBox = el("textarea", { class: "field", rows: "3", placeholder: "Notes", "aria-label": "Notes" });
    notesBox.value = row.notes ?? "";
    // area and country (ADR 0033); the list offers the areas your other sites use
    const areaNames = el("datalist", { id: "site-area-names" },
      [...new Set([...siteRows.values()].map((s) => s.area).filter(Boolean))].sort()
        .map((a) => el("option", { value: a })));
    const area = el("input", { type: "text", class: "field", value: row.area ?? "", placeholder: "Area, e.g. Key Largo",
      "aria-label": "Area", list: "site-area-names", autocomplete: "off" });
    const country = el("input", { type: "text", class: "field", value: row.country ?? "", placeholder: "Country",
      "aria-label": "Country", autocomplete: "off" });
    const where = el("p", { class: "muted small" }, coords(pos.lat, pos.lon));
    const status = el("p", { class: "pop-status", hidden: true });
    const say = (text, tone = "info") => {
      Object.assign(status, { textContent: text, hidden: !text });
      status.dataset.tone = tone;
    };
    const move = el("button", { type: "button", class: "btn" }, "Move pin");
    move.addEventListener("click", () => {
      marker = new maplibregl.Marker({ draggable: true, color: t.wish }).setLngLat([pos.lon, pos.lat]).addTo(map);
      marker.on("dragend", () => {
        const ll = marker.getLngLat();
        pos = { lat: ll.lat, lon: ll.lng };
        where.textContent = `${coords(pos.lat, pos.lon)} (moved, not saved yet)`;
      });
      Object.assign(move, { disabled: true, textContent: "Drag the pin on the map" });
    });
    const confirm = el("div", { class: "confirm", hidden: true });
    const remove = el("button", { type: "button", class: "btn btn-danger" }, "Delete site");
    remove.addEventListener("click", () => {
      confirm.hidden = false;
      confirm.replaceChildren(el("p", {}, deleteQuestion(row.name, p.dive_count ?? 0)),
        el("div", { class: "pop-actions" },
          el("button", { type: "button", class: "btn btn-danger", onclick: async () => {
            say("Deleting…");
            const r = await api.del(`/api/sites/${p.id}`);
            if (!r.ok) return say(r.error, "error");
            close();
            await sites.refresh();
            loadBadge(); // its dives are back in the inbox
          } }, "Delete"),
          el("button", { type: "button", class: "btn", onclick: () => { confirm.hidden = true; } }, "Keep it")));
    });
    // a shared site someone else added: only your wishlist and notes change here (ADR 0055)
    const editable = row.editable !== false;
    for (const input of [name, kind, area, country]) input.disabled = !editable;
    const form = el("form", { class: "site-edit" },
      el("button", { type: "button", class: "icon-btn close", "aria-label": "Close", onclick: close }, "×"),
      el("div", { class: "pop-kind" }, editable ? "Edit site" : "Your note on this shared site"),
      name, kind, el("div", { class: "row" }, area, country), areaNames,
      el("label", { class: "check" }, wish, " On my wishlist"), notesBox,
      editable ? el("div", { class: "row" }, move, where) : where,
      editable ? null : el("p", { class: "muted small" }, NOT_YOURS),
      status,
      el("div", { class: "pop-actions" },
        el("button", { type: "submit", class: "btn btn-accent" }, "Save"),
        el("button", { type: "button", class: "btn", onclick: () => { endEdit?.(); open(feature); } }, "Cancel"),
        editable ? remove : null),
      confirm);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const c = siteChanges(row, { name: name.value, kind: kind.value, wishlist: wish.checked,
        notes: notesBox.value, lat: pos.lat, lon: pos.lon, area: area.value, country: country.value });
      if (!c.ok) return say(c.error, "error");
      if (!Object.keys(c.patch).length) { endEdit?.(); open(feature); return; }
      say("Saving…");
      const r = await api.patch(`/api/sites/${p.id}`, c.patch);
      if (!r.ok) return say(r.error, "error");
      endEdit?.();
      await reopen(p.id);
    });
    node.replaceChildren(form);
    (editable ? name : notesBox).focus();
  }

  async function open(feature) {
    endEdit?.();
    const p = feature.properties;
    current = p.id;
    sites.select(p.id);
    const [lon, lat] = feature.geometry.coordinates;
    const list = el("ol", { class: "dive-list" }, el("li", { class: "muted" }, "Loading dives…"));
    const notesText = siteRows.get(p.id)?.notes;
    const where = [siteRows.get(p.id)?.area, siteRows.get(p.id)?.country].filter(Boolean).join(" · ");
    node.replaceChildren(...[
      el("button", { type: "button", class: "icon-btn close", "aria-label": "Close", onclick: close }, "×"),
      el("div", { class: "pop-kind" }, p.wishlist && !p.dive_count ? "Wishlist" : p.kind || "Site"),
      el("h2", {}, p.name),
      where ? el("p", { class: "site-area" }, el("a", { href: "/sites", title: "All your sites by area" }, where)) : null,
      el("p", { class: "muted small" }, coords(lat, lon),
        p.last_dived ? ` · last dived ${formatDay(dayOf(p.last_dived))}` : ""),
      notesText ? el("p", { class: "site-notes" }, notesText) : null,
      el("button", { type: "button", class: "chip edit-site", onclick: () => edit(feature) }, "Edit site"),
      outlookStrip(p.id, { units }), // dive outlook, ADR 0050
      list,
    ].filter(Boolean));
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
