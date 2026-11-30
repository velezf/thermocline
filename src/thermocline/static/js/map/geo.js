// Bounding-box and distance helpers. A bbox is [west, south, east, north] in degrees,
// the order docs/api.md uses for ?bbox=w,s,e,n.

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const wrapLon = (lon) => (lon >= -180 && lon <= 180 ? lon : ((((lon + 180) % 360) + 360) % 360) - 180);

// MapLibre's map.getBounds().toArray() -> [[w, s], [e, n]] -> bbox the server accepts.
// Views spanning the antimeridian (or the whole globe) widen to the full longitude range,
// because a w > e box is not something every endpoint handles.
export function boundsToBbox([[w, s], [e, n]]) {
  const south = clamp(s, -90, 90);
  const north = clamp(n, -90, 90);
  if (e - w >= 360) return [-180, south, 180, north];
  const west = wrapLon(w);
  const east = wrapLon(e);
  if (west > east) return [-180, south, 180, north];
  return [west, south, east, north];
}

const round = (v, digits) => {
  const f = 10 ** digits;
  return Math.round(v * f) / f;
};

export function bboxParam(bbox, digits = 4) {
  return bbox.map((v) => round(v, digits)).join(",");
}

export function bboxContains(outer, inner) {
  if (!outer || !inner) return false;
  return inner[0] >= outer[0] && inner[1] >= outer[1] && inner[2] <= outer[2] && inner[3] <= outer[3];
}

export function padBbox([w, s, e, n], frac) {
  const dx = (e - w) * frac;
  const dy = (n - s) * frac;
  return [clamp(w - dx, -180, 180), clamp(s - dy, -90, 90), clamp(e + dx, -180, 180), clamp(n + dy, -90, 90)];
}

const EARTH_R = 6371008.8; // mean radius, metres
const rad = (d) => (d * Math.PI) / 180;

export function distanceM(lat1, lon1, lat2, lon2) {
  const dLat = rad(lat2 - lat1);
  const dLon = rad(lon2 - lon1);
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_R * Math.asin(Math.min(1, Math.sqrt(a)));
}

// Bbox around the Point features of a FeatureCollection, or null when there are none.
export function geojsonBbox(fc) {
  let box = null;
  for (const f of fc?.features ?? []) {
    if (f?.geometry?.type !== "Point") continue;
    const [lon, lat] = f.geometry.coordinates;
    box = box
      ? [Math.min(box[0], lon), Math.min(box[1], lat), Math.max(box[2], lon), Math.max(box[3], lat)]
      : [lon, lat, lon, lat];
  }
  return box;
}
