// Deep link into the home map: `/?site=<id>&lat=<lat>&lon=<lon>` (the logbook sheet's
// "show on map" link). Returns null when the query carries nothing usable.
export const DEEP_LINK_ZOOM = 12;

const num = (v) => (v == null || v.trim() === "" ? NaN : Number(v));

export function parseDeepLink(search) {
  const q = new URLSearchParams(search);
  const id = num(q.get("site"));
  const siteId = Number.isInteger(id) && id > 0 ? id : null;
  const lat = num(q.get("lat"));
  const lon = num(q.get("lon"));
  const center = Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180
    ? [lon, lat] : null;
  if (siteId == null && center == null) return null;
  return { siteId, center, zoom: DEEP_LINK_ZOOM };
}

// --- Open in Windy: https://www.windy.com/?[overlay,]lat,lon,zoom (checked live 2026-12-01:
// no overlay is wind, "currents" and "sst" open those). Windy's zoom is one more than MapLibre's
// for the same scale.
const wrapLon = (lon) => ((((lon + 180) % 360) + 360) % 360) - 180;

export function windyUrl({ lat, lon, zoom }, overlay = null) {
  const z = Math.max(3, Math.min(17, Math.round(zoom + 1)));
  const at = `${lat.toFixed(3)},${wrapLon(lon).toFixed(3)},${z}`;
  return `https://www.windy.com/?${overlay ? `${overlay},` : ""}${at}`;
}

// The Windy overlay for the layers that are on: wind particles show Windy's wind (its
// default), else currents, else sea temperature.
export function windyOverlay(onIds) {
  const on = new Set(onIds);
  if (on.has("wind_particles")) return null;
  if (on.has("currents") || on.has("currents_arrows") || on.has("current_particles")) return "currents";
  if (on.has("sst") || on.has("sst_anomaly") || on.has("sst_model")) return "sst";
  return null;
}
