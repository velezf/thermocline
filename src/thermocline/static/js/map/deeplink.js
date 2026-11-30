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
