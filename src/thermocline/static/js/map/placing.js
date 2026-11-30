// Decisions for placing dives on a site in the inbox (POST /api/dives/<id>/site and
// /api/dives/site-bulk, docs/api.md).
import { distanceLabel } from "./format.js";

// Turn the server's answer into what the UI should do next.
export function interpretSiteResponse(status, body) {
  if (status >= 200 && status < 300 && body) {
    return { kind: "saved", siteId: body.site_id ?? body.site?.id ?? null, dive: body };
  }
  if (status === 409 && body?.error === "nearby" && body.nearby?.length) {
    const nearby = [...body.nearby].sort((a, b) => (a.distance_m ?? 0) - (b.distance_m ?? 0));
    const best = nearby[0];
    return { kind: "nearby", nearby, best,
      prompt: `Same as ${best.name} (${distanceLabel(best.distance_m)})?` };
  }
  if (status === 0) return { kind: "error", message: "Network error" };
  return { kind: "error", message: body?.error || `HTTP ${status}` };
}

const round6 = (v) => Math.round(v * 1e6) / 1e6;

export function buildNewSitePayload({ name, lat, lon, kind = "other", poiId = null, force = false }) {
  const clean = (name ?? "").trim();
  if (!clean) throw new Error("Give the site a name");
  if (!Number.isFinite(lat) || lat < -90 || lat > 90) throw new Error("lat out of range");
  if (!Number.isFinite(lon) || lon < -180 || lon > 180) throw new Error("lon out of range");
  const site = { name: clean, lat: round6(lat), lon: round6(lon), kind };
  if (poiId != null) site.poi_id = poiId;
  return { new_site: site, force: Boolean(force) };
}

// The first selected dive creates/gets the site; the rest follow via site-bulk.
export function splitSelection(ids) {
  return { first: ids.length ? ids[0] : null, rest: ids.slice(1) };
}

export function orderSelection(order, selected) {
  return order.filter((id) => selected.has(id));
}

// After placing `removed`, select the dive that followed the last of them in the list
// (trip memory: carry on down the list), else the nearest one before.
export function nextSelection(order, removed) {
  const gone = new Set(removed);
  const lastIdx = Math.max(-1, ...order.map((id, i) => (gone.has(id) ? i : -1)));
  for (let i = lastIdx + 1; i < order.length; i++) if (!gone.has(order[i])) return order[i];
  for (let i = lastIdx - 1; i >= 0; i--) if (!gone.has(order[i])) return order[i];
  return null;
}
