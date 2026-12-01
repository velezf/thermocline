// Site inbox `/inbox`: put each unplaced dive on a site, Google-Maps easy.
// List on the left (oldest first, grouped by day); picker map on the right.
import { getUnits } from "../units.js";
import { api } from "./api.js";
import { formatDay, formatTime, groupByDay } from "./dates.js";
import { coords, diveStats, diveTitle, poiKindLabel, poiKindToSiteKind, SITE_KINDS } from "./format.js";
import { addIcons, createMap, fitBbox, maplibregl, mountBasemapChoice, onReady, WORLD_VIEW } from "./mapcore.js";
import { createPoiLayer, createSitesLayer } from "./overlays.js";
import { createReefZones } from "./reefs.js";
import { buildNewSitePayload, findSpotsRequest, findSpotsSummary, focusDives, interpretSiteResponse, nextSelection,
  orderSelection, parseFocusList, siteSuggestions, splitSelection, toSummary } from "./placing.js";
import { boundsToBbox } from "./geo.js";
import { coordinateItem, firstResult, groupSearchResults, isSearchable, planSearch } from "./search.js";
import { themeColors } from "./theme.js";
import { createToast, el } from "./ui.js";
import { debounce } from "./util.js";

const $ = (sel) => document.querySelector(sel);
const units = await getUnits();
const t = themeColors();
const toast = createToast($("#toast"));
const listNode = $("#inbox-list");

const state = {
  dives: [],
  selected: new Set(),
  anchor: null, // for shift-click ranges
  sites: null, // [Site] for search; null when unavailable
};

const map = createMap($("#picker-map"), WORLD_VIEW, { units });
mountBasemapChoice(map, $("#basemap-choice"));
let sites = null;
let popup = null;
let draft = null; // {marker, popup, nameTouched}

// `/inbox?dive=<id>` (Change site / Place this dive on the logbook sheet): only that dive and
// its same-day, same-site companions; back to its sheet once they are all placed.
// `/inbox?dives=<id>,<id>` (the logbook's batch Change site): exactly those dives; back to the logbook.
const focusIds = parseFocusList(location.search);
let focus = null; // {id, title, siteName, back, list}

// ---------------- list ----------------
const order = () => state.dives.map((d) => d.id);
const selectedIds = () => orderSelection(order(), state.selected);

async function loadFocus(id) {
  const one = await api.get(`/api/dives/${id}`);
  if (!one.ok || !one.data) {
    $("#inbox-summary").textContent = one.status === 404 ? "That dive doesn't exist." : `Couldn't load the dive (${one.error}).`;
    return false;
  }
  const target = toSummary(one.data);
  const pool = target.site_id == null ? await api.get("/api/dives/inbox") : await api.get("/api/dives", { site_id: target.site_id });
  state.dives = focusDives(target, pool.ok && Array.isArray(pool.data) ? pool.data : []);
  state.selected = new Set([id]);
  state.anchor = id;
  focus = { id, title: diveTitle(target), siteName: target.site_name, back: `/dives/${id}`, list: false };
  $("#inbox-title").textContent = focus.siteName ? "Change site" : "Place dive";
  const back = $("#focus-back");
  back.href = `/dives/${id}`;
  back.hidden = false;
  renderList();
  return true;
}

function focusSummary() {
  if (focus.list) return `${focus.title} from the logbook, all selected. Pick a site on the left, search, or drop a pin.`;
  const others = state.dives.length - 1;
  const where = focus.siteName ? `${focus.title} is at ${focus.siteName}.` : `${focus.title} has no site yet.`;
  const day = others > 0
    ? ` That day's other ${others === 1 ? "dive" : `${others} dives`} ${focus.siteName ? "there" : "without a site"} ${others === 1 ? "is" : "are"} listed too; select them to move them together.`
    : "";
  return `${where} Pick a site on the left, search, or drop a pin.${day}`;
}

async function loadFocusList(ids) {
  const r = await api.get("/api/dives");
  const wanted = new Set(ids);
  const found = r.ok && Array.isArray(r.data) ? r.data.filter((d) => wanted.has(d.id)) : [];
  if (!found.length) {
    $("#inbox-summary").textContent = r.ok ? "Those dives don't exist." : `Couldn't load the dives (${r.error}).`;
    return false;
  }
  state.dives = found.sort((a, b) => (a.start_local < b.start_local ? -1 : a.start_local > b.start_local ? 1 : a.id - b.id));
  state.selected = new Set(state.dives.map((d) => d.id));
  state.anchor = state.dives[0].id;
  const placed = state.dives.some((d) => d.site_id != null);
  focus = { id: null, title: `${found.length} dive${found.length === 1 ? "" : "s"}`, siteName: null, back: "/logbook", list: true };
  $("#inbox-title").textContent = placed ? "Change site" : "Place dives";
  const back = $("#focus-back");
  back.href = "/logbook";
  back.textContent = "\u2190 Back to the logbook";
  back.hidden = false;
  renderList();
  return true;
}

async function loadInbox() {
  if (focusIds.length === 1) return loadFocus(focusIds[0]);
  if (focusIds.length > 1) return loadFocusList(focusIds);
  const r = await api.get("/api/dives/inbox");
  if (!r.ok || !Array.isArray(r.data)) {
    $("#inbox-summary").textContent = r.status === 404 ? "The dive API isn't available yet." : `Couldn't load dives (${r.error}).`;
    return false;
  }
  state.dives = r.data;
  if (state.dives.length) state.selected = new Set([state.dives[0].id]);
  renderList();
  return true;
}

function renderList() {
  const n = state.dives.length;
  renderSuggestions();
  $("#inbox-summary").textContent = focus ? (n ? focusSummary() : `Done. Back to the ${focus.list ? "logbook" : "dive"}…`)
    : n ? `${n} dive${n === 1 ? "" : "s"} need${n === 1 ? "s" : ""} a site. Pick one or more, then choose where.`
      : "Every dive has a site.";
  const sel = state.selected.size;
  $("#selection-count").textContent = sel > 1 ? `${sel} selected` : "";
  $("#suggest-view").disabled = sel === 0;
  if (!n) {
    listNode.replaceChildren(focus
      ? el("div", { class: "empty" }, el("a", { href: focus.back, class: "btn" }, focus.list ? "Back to the logbook" : "Back to the dive"))
      : el("div", { class: "empty" }, el("p", {}, "All caught up."), el("a", { href: "/", class: "btn" }, "Back to the map")));
    return;
  }
  listNode.replaceChildren(...groupByDay(state.dives).map(({ day, dives }) => el("section", { class: "day" },
    el("header", { class: "day-head" },
      el("span", {}, formatDay(day)),
      el("button", { type: "button", class: "chip", onclick: () => selectDay(dives) },
        dives.length > 1 ? `Select day (${dives.length})` : "Select day")),
    dives.map(diveRow))));
  listNode.querySelector(".dive-item.selected")?.scrollIntoView({ block: "nearest" });
}

function diveRow(d) {
  const on = state.selected.has(d.id);
  const box = el("input", { type: "checkbox", checked: on, "aria-label": `Select ${diveTitle(d)}`,
    onclick: (e) => { e.stopPropagation(); toggle(d.id, e.target.checked); } });
  return el("div", { class: `dive-item${on ? " selected" : ""}`, role: "option", "aria-selected": String(on),
    tabindex: "0", dataset: { id: d.id },
    onclick: (e) => clickRow(d.id, e),
    onkeydown: (e) => {
      if (e.key === " " || e.key === "Enter") { e.preventDefault(); clickRow(d.id, e); }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const ids = order();
        const next = ids[ids.indexOf(d.id) + (e.key === "ArrowDown" ? 1 : -1)];
        if (next != null) { clickRow(next, e); listNode.querySelector(`[data-id="${next}"]`)?.focus(); }
      }
    } },
  box,
  el("div", { class: "dive-main" },
    el("span", { class: "dive-title" }, diveTitle(d), el("span", { class: "dive-time" }, formatTime(d.start_local))),
    el("span", { class: "dive-stats" }, diveStats(d, units))));
}

function clickRow(id, e) {
  const ids = order();
  if (e.shiftKey && state.anchor != null) {
    const [a, b] = [ids.indexOf(state.anchor), ids.indexOf(id)].sort((x, y) => x - y);
    state.selected = new Set(ids.slice(a, b + 1));
  } else if (e.metaKey || e.ctrlKey) {
    toggle(id, !state.selected.has(id));
    return;
  } else {
    state.selected = new Set([id]);
  }
  state.anchor = id;
  renderList();
}

function toggle(id, on) {
  if (on) state.selected.add(id);
  else state.selected.delete(id);
  state.anchor = id;
  renderList();
}

function selectDay(dives) {
  state.selected = new Set(dives.map((d) => d.id));
  state.anchor = dives[0].id;
  renderList();
}

// ---------------- map: opening view ----------------
const REASONS = {
  trip: "Opened near the other dives from this trip.",
  last_site: "Opened at your last site.",
  world: "Pick a site on the left, search, or click the map to drop a pin.",
};

async function suggestView({ animate }) {
  const [first] = selectedIds();
  if (first == null) return;
  const r = await api.get("/api/suggest-view", { dive_id: first });
  if (!r.ok || !Number.isFinite(r.data?.lat)) return;
  const camera = { center: [r.data.lon, r.data.lat], zoom: r.data.zoom ?? 10 };
  if (animate) map.flyTo({ ...camera, duration: 1800, essential: true });
  else map.jumpTo(camera);
  $("#picker-hint").textContent = REASONS[r.data.reason] ?? REASONS.world;
}

$("#suggest-view").addEventListener("click", () => suggestView({ animate: true }));

// ---------------- "Use a site": existing sites for the selection ----------------
const SUGGEST_LIMIT = 6;
const REASON_TEXT = {
  day: () => "used that day",
  trip: (s) => `same trip · ${formatDay(s.day)}`,
  recent: (s) => `last dived ${formatDay(s.day)}`,
  other: () => "not dived yet",
};

async function refreshAllDives() {
  const r = await api.get("/api/dives");
  state.allDives = r.ok && Array.isArray(r.data) ? r.data : [];
  renderSuggestions();
}

function currentSuggestions() {
  const targets = state.dives.filter((d) => state.selected.has(d.id));
  return siteSuggestions({ targets, dives: state.allDives ?? [], sites: state.sites ?? [], limit: SUGGEST_LIMIT });
}

const toastUi = {
  status: (text, tone) => { if (text) toast(text, { tone: tone === "error" ? "error" : "info" }); },
  onNearby: () => {},
};

function renderSuggestions() {
  const node = $("#site-suggestions");
  if (!node) return;
  const list = state.selected.size ? currentSuggestions() : [];
  node.hidden = !list.length;
  if (!list.length) return node.replaceChildren();
  const n = state.selected.size;
  node.replaceChildren(
    el("h2", {}, n > 1 ? `Use a site for the ${n} selected dives` : "Use a site"),
    el("div", { class: "suggest-list" }, list.map((s) => el("button", {
      type: "button", class: `suggestion reason-${s.reason}`,
      title: `Put the selected dive${n === 1 ? "" : "s"} at ${s.site.name}`,
      onclick: () => place({ siteId: s.site.id, name: s.site.name }, toastUi),
    }, el("span", { class: "suggest-name" }, s.site.name),
    el("span", { class: "suggest-why" }, [s.site.area, REASON_TEXT[s.reason](s)].filter(Boolean).join(" · "))))));
}

// Open on a site the selection's day or trip already uses, else ask the server (suggest-view).
async function openingView() {
  const [top] = currentSuggestions();
  if (top && (top.reason === "day" || top.reason === "trip")) {
    map.jumpTo({ center: [top.site.lon, top.site.lat], zoom: 13 });
    $("#picker-hint").textContent = `Opened at ${top.site.name}, ${REASON_TEXT[top.reason](top)}.`;
    return;
  }
  await suggestView({ animate: false });
}

// ---------------- placing ----------------
function closePopups() {
  popup?.remove();
  popup = null;
  draft?.popup.remove();
  draft?.marker.remove();
  draft = null;
}

// target: {siteId, name} | {newSite: {name, lat, lon, kind, poiId}, force}
// ui: {status(el), onNearby(result)} so the open popup can show progress and the 409 prompt.
async function place(target, ui) {
  const ids = selectedIds();
  const { first, rest } = splitSelection(ids);
  if (first == null) {
    toast("Select a dive on the left first.", { tone: "warn" });
    return;
  }
  let body;
  try {
    body = target.siteId != null ? { site_id: target.siteId } : buildNewSitePayload({ ...target.newSite, force: target.force });
  } catch (err) {
    ui.status(err.message, "error");
    return;
  }
  ui.status("Saving…");
  const r = await api.post(`/api/dives/${first}/site`, body);
  const outcome = interpretSiteResponse(r.status, r.data);
  if (outcome.kind === "nearby") {
    ui.onNearby(outcome);
    return;
  }
  if (outcome.kind === "error") {
    ui.status(outcome.message, "error");
    return;
  }
  const siteId = outcome.siteId ?? target.siteId;
  const placed = [first];
  if (rest.length) {
    const bulk = await api.post("/api/dives/site-bulk", { dive_ids: rest, site_id: siteId });
    if (bulk.ok) placed.push(...rest);
    else toast(`Placed 1 dive; the other ${rest.length} failed (${bulk.error}).`, { tone: "error", ms: 6000 });
  }
  const siteName = outcome.dive?.site?.name ?? outcome.dive?.site_name ?? target.name ?? target.newSite?.name ?? "the site";
  const next = nextSelection(order(), placed);
  const gone = new Set(placed);
  state.dives = state.dives.filter((d) => !gone.has(d.id));
  state.selected = new Set(next != null ? [next] : []);
  state.anchor = next;
  closePopups();
  renderList(); // the map stays put: the next dive was probably nearby (trip memory)
  if (placed.length === ids.length) {
    toast(`Placed ${placed.length} dive${placed.length === 1 ? "" : "s"} at ${siteName}.`, { tone: "ok" });
  }
  if (focus && state.dives.length === 0) {
    setTimeout(() => location.assign(focus.back), 900); // done: back to the sheet or logbook
    return;
  }
  sites?.refresh();
  refreshSiteList();
  refreshAllDives();
}

// Popup body with a status line and room for the "Same as X?" prompt.
function placeUi(container, retry) {
  const status = el("p", { class: "pop-status", hidden: true });
  const prompt = el("div", { class: "nearby", hidden: true });
  container.append(status, prompt);
  const ui = {
    status(text, tone = "info") {
      status.textContent = text;
      status.dataset.tone = tone;
      status.hidden = !text;
    },
    onNearby(outcome) {
      status.hidden = true;
      prompt.hidden = false;
      prompt.replaceChildren(
        el("p", {}, outcome.prompt),
        el("div", { class: "pop-actions" },
          el("button", { type: "button", class: "btn btn-accent",
            onclick: () => place({ siteId: outcome.best.id, name: outcome.best.name }, ui) }, "Use existing"),
          el("button", { type: "button", class: "btn", onclick: () => { prompt.hidden = true; retry(true); } },
            "Create anyway")));
    },
  };
  return ui;
}

function showPopup(lngLat, body) {
  const p = new maplibregl.Popup({ className: "tc-popup", offset: 12, maxWidth: "300px" })
    .setLngLat(lngLat).setDOMContent(body).addTo(map);
  p.on("close", () => { if (popup === p) popup = null; });
  popup = p;
}

function useButton(label = "Use this site") {
  const n = state.selected.size;
  return el("button", { type: "button", class: "btn btn-accent", disabled: n === 0 },
    n > 1 ? `${label} for ${n} dives` : label);
}

function sitePopup(feature) {
  closePopups();
  const p = feature.properties;
  const [lon, lat] = feature.geometry.coordinates;
  const body = el("div", {},
    el("div", { class: "pop-kind" }, p.dive_count ? `Your site · ${p.dive_count} dive${p.dive_count === 1 ? "" : "s"}` : "Your site · wishlist"),
    el("h3", {}, p.name),
    el("p", { class: "muted small" }, coords(lat, lon)));
  const btn = useButton();
  body.append(el("div", { class: "pop-actions" }, btn));
  const ui = placeUi(body, () => {});
  btn.addEventListener("click", () => place({ siteId: p.id, name: p.name }, ui));
  showPopup([lon, lat], body);
}

function poiPopup(feature) {
  closePopups();
  const p = feature.properties;
  const [lon, lat] = feature.geometry.coordinates;
  const name = p.name || poiKindLabel(p.kind);
  const body = el("div", {},
    el("div", { class: "pop-kind", dataset: { kind: p.kind } }, poiKindLabel(p.kind)),
    el("h3", {}, name),
    el("p", { class: "muted small" }, coords(lat, lon)));
  const btn = useButton();
  body.append(el("div", { class: "pop-actions" }, btn));
  const go = (force = false) => place({ newSite: { name, lat, lon, kind: poiKindToSiteKind(p.kind), poiId: p.id }, force }, ui);
  const ui = placeUi(body, go);
  btn.addEventListener("click", () => go(false));
  showPopup([lon, lat], body);
}

// Click (or long-press) on empty water: a draggable pin with a name field.
function dropPin(lngLat) {
  if (draft) {
    draft.marker.setLngLat(lngLat);
    draft.moved();
    return;
  }
  closePopups();
  // Keep the form clear of the search box: nudge the map if the pin is near the top.
  const y = map.project(lngLat).y;
  if (y < 340) map.panBy([0, y - 340], { duration: 400 });
  const name = el("input", { type: "text", class: "field", placeholder: "Name this site", "aria-label": "Site name", maxlength: "120" });
  const kind = el("select", { class: "field", "aria-label": "Kind" },
    SITE_KINDS.map((k) => el("option", { value: k, selected: k === "reef" }, k[0].toUpperCase() + k.slice(1))));
  const where = el("p", { class: "muted small" });
  const save = useButton("Save site");
  const cancel = el("button", { type: "button", class: "btn", onclick: closePopups }, "Cancel");
  const body = el("form", { class: "drop-form", onsubmit: (e) => { e.preventDefault(); go(false); } },
    el("div", { class: "pop-kind" }, "New site"), name, el("div", { class: "row" }, kind), where,
    el("div", { class: "pop-actions" }, save, cancel));
  save.type = "submit";
  const ui = placeUi(body, (force) => go(force));
  const marker = new maplibregl.Marker({ draggable: true, color: t.accent }).setLngLat(lngLat).addTo(map);
  const pop = new maplibregl.Popup({ className: "tc-popup", offset: 36, closeOnClick: false, closeButton: false, maxWidth: "300px" })
    .setLngLat(lngLat).setDOMContent(body).addTo(map);
  let touched = false;
  let seq = 0;
  name.addEventListener("input", () => { touched = name.value.trim() !== ""; });

  async function moved() {
    const ll = marker.getLngLat();
    pop.setLngLat(ll);
    where.textContent = coords(ll.lat, ll.lng);
    if (touched) return;
    const mine = ++seq;
    name.placeholder = "Looking up the place…";
    const r = await api.get("/api/reverse", { lat: ll.lat.toFixed(6), lon: ll.lng.toFixed(6) });
    if (mine !== seq || touched) return;
    name.placeholder = "Name this site";
    if (r.ok && r.data?.name) name.value = r.data.name;
  }

  function go(force) {
    const ll = marker.getLngLat();
    place({ newSite: { name: name.value, lat: ll.lat, lon: ll.lng, kind: kind.value }, force }, ui);
  }

  marker.on("drag", () => pop.setLngLat(marker.getLngLat()));
  marker.on("dragend", moved);
  draft = { marker, popup: pop, moved };
  moved();
  setTimeout(() => name.focus({ preventScroll: true }), 50);
}

// ---------------- search ----------------
const searchInput = $("#place-search");
const resultsNode = $("#search-results");
let searchSeq = 0;
let lastGroups = [];
let active = -1;

let poiLayer = null;

async function refreshSiteList() {
  const r = await api.get("/api/sites");
  state.sites = r.ok && Array.isArray(r.data) ? r.data : null;
  poiLayer?.hideIds((state.sites ?? []).map((s) => s.poi_id));
  renderSuggestions();
}

// Place search results are kept per query: typing never calls /api/geocode (Nominatim
// policy, ADR 0008); Enter does, once per query (planSearch in search.js).
let lastPlaceQuery = null;
let lastPlaces = { ok: false, status: 0, data: null, skipped: true };

async function runSearch(trigger = "input") {
  const q = searchInput.value;
  const plan = planSearch({ trigger, q, lastPlaceQuery });
  if (!isSearchable(q)) {
    resultsNode.hidden = true;
    return false;
  }
  if (!plan.local) return false;
  const mine = ++searchSeq;
  resultsNode.hidden = false;
  resultsNode.replaceChildren(el("div", { class: "muted small pad" }, "Searching…"));
  const sameQuery = lastPlaceQuery != null && q.trim().toLowerCase() === lastPlaceQuery.trim().toLowerCase();
  const placesReq = plan.places
    ? api.get("/api/geocode", { q })
    : Promise.resolve(sameQuery ? lastPlaces : { ok: false, status: 0, data: null, skipped: true });
  // coordinates need no lookup: their one result is a pin at that point
  const [places, pois] = coordinateItem(q)
    ? [{ ok: true, data: null }, { ok: false, data: null }]
    : await Promise.all([placesReq, api.get("/api/pois", { q })]);
  if (mine !== searchSeq) return true;
  if (plan.places) { lastPlaceQuery = q; lastPlaces = places; }
  const groups = groupSearchResults({
    sites: state.sites,
    pois: pois.ok ? pois.data : null,
    places: places.ok ? places.data : null,
  }, q, units);
  lastGroups = groups;
  active = groups.length ? 0 : -1;
  const offline = places.skipped
    ? el("div", { class: "muted small pad" }, "Press Enter to search places too.")
    : !places.ok ? el("div", { class: "muted small pad" },
      places.status === 503 ? "Place search is offline." : "Place search unavailable.") : null;
  if (!groups.length) {
    resultsNode.replaceChildren(el("div", { class: "muted small pad" }, "No matches."), offline ?? "");
    return true;
  }
  let i = 0;
  resultsNode.replaceChildren(...groups.map((g) => el("div", { class: "result-group" },
    el("div", { class: "result-label" }, g.label),
    g.items.map((item) => {
      const idx = i++;
      return el("button", { type: "button", class: `result${idx === active ? " active" : ""}`, role: "option",
        dataset: { idx, type: item.type }, onmousedown: (e) => e.preventDefault(), onclick: () => choose(item) },
      el("span", { class: "result-name" }, item.name), item.sub ? el("span", { class: "result-sub" }, item.sub) : "");
    }))), offline ?? "");
  return true;
}

const flat = () => lastGroups.flatMap((g) => g.items);

function choose(item) {
  resultsNode.hidden = true;
  searchInput.blur();
  if (item.type === "coords") {
    map.jumpTo({ center: [item.lon, item.lat], zoom: Math.max(map.getZoom(), 16) });
    dropPin({ lng: item.lon, lat: item.lat });
    return;
  }
  if (item.type === "place") {
    if (Array.isArray(item.bbox) && item.bbox.length === 4) fitBbox(map, item.bbox.map(Number), { maxZoom: 13 });
    else map.flyTo({ center: [item.lon, item.lat], zoom: 12, duration: 1600 });
    return;
  }
  map.flyTo({ center: [item.lon, item.lat], zoom: Math.max(map.getZoom(), 14), duration: 1600, essential: true });
  const feature = item.type === "site"
    ? sites?.find(item.id) ?? { properties: { ...item.site, dive_count: 0 }, geometry: { type: "Point", coordinates: [item.lon, item.lat] } }
    : item.feature;
  map.once("moveend", () => (item.type === "site" ? sitePopup(feature) : poiPopup(feature)));
}

searchInput.addEventListener("input", debounce(() => runSearch("input"), 300));
searchInput.addEventListener("focus", () => { if (lastGroups.length && isSearchable(searchInput.value)) resultsNode.hidden = false; });
searchInput.addEventListener("blur", () => setTimeout(() => { resultsNode.hidden = true; }, 150));
searchInput.addEventListener("keydown", (e) => {
  const items = flat();
  if (e.key === "Escape") { resultsNode.hidden = true; searchInput.blur(); return; }
  if (e.key === "Enter") {
    e.preventDefault();
    // coordinates: straight to the pin, even before the typing search has run
    const coords = coordinateItem(searchInput.value);
    if (coords) { choose(coords); return; }
    // First Enter on a query searches places too; the next Enter picks the highlighted result.
    if (planSearch({ trigger: "enter", q: searchInput.value, lastPlaceQuery }).places) {
      runSearch("enter");
      return;
    }
    const pick = items[active] ?? firstResult(lastGroups);
    if (pick) choose(pick);
    return;
  }
  if ((e.key === "ArrowDown" || e.key === "ArrowUp") && items.length) {
    e.preventDefault();
    active = (active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    for (const b of resultsNode.querySelectorAll(".result")) b.classList.toggle("active", Number(b.dataset.idx) === active);
    resultsNode.querySelector(".result.active")?.scrollIntoView({ block: "nearest" });
  }
});
// ---------------- find dive spots in this view (POST /api/pois/fetch, ADR 0041) ----------------
const findSpots = $("#find-spots");
findSpots.addEventListener("click", async () => {
  let req;
  try {
    req = findSpotsRequest(boundsToBbox(map.getBounds().toArray()));
  } catch (err) {
    toast(err.message, { tone: "warn" });
    return;
  }
  const label = findSpots.textContent;
  findSpots.disabled = true;
  findSpots.textContent = "Looking for dive spots…";
  const r = await api.post("/api/pois/fetch", req);
  findSpots.disabled = false;
  findSpots.textContent = label;
  if (!r.data?.fetched) {
    toast(r.status === 503 ? "Looking up dive spots needs the network, which is off." : `Could not look: ${r.error}`, { tone: "error" });
    return;
  }
  toast(findSpotsSummary(r.data), { tone: r.ok ? "ok" : "error", ms: 8000 });
  await poiLayer?.reload();
  if (isSearchable(searchInput.value)) runSearch("input");
});

document.addEventListener("keydown", (e) => {
  if (e.key === "/" && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); searchInput.focus(); }
  if (e.key === "Escape" && draft) closePopups();
});

// ---------------- wire up ----------------
onReady(map, async () => {
  addIcons(map, t);
  poiLayer = createPoiLayer(map, {
    onClick: (f) => poiPopup(f),
    onStatus: (s) => { if (s.state === "error" && s.permanent) $("#picker-hint").dataset.pois = "off"; },
  });
  sites = createSitesLayer(map, t, { onClick: (f) => sitePopup(f) });
  createReefZones(map, { visible: true }); // reef outlines help place a pin (below sites and POIs)

  map.on("click", (e) => {
    const hits = map.queryRenderedFeatures(e.point, { layers: ["sites", "pois"].filter((id) => map.getLayer(id)) });
    if (hits.length) return; // the layer's own click handler opens its popup
    if (popup) { closePopups(); return; } // first click just dismisses an open popup
    dropPin(e.lngLat);
  });
  setupLongPress();

  const [ok] = await Promise.all([loadInbox(), sites.refresh(), refreshSiteList(), refreshAllDives()]);
  if (ok) await openingView();
  poiLayer.load();
  window.thermocline = { map, sites, state };
});

// Touch: hold for half a second to drop a pin.
function setupLongPress() {
  let timer = null;
  const cancel = () => { clearTimeout(timer); timer = null; };
  map.on("touchstart", (e) => {
    if (e.originalEvent.touches.length !== 1) return cancel();
    const lngLat = e.lngLat;
    timer = setTimeout(() => { timer = null; dropPin(lngLat); }, 550);
  });
  map.on("touchend", cancel);
  map.on("touchmove", cancel);
  map.on("movestart", cancel);
}
