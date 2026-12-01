// Animated particles for gridded surface vectors: wind now, currents later (ADR 0044). Pure:
// decoding a field from GET /api/particles/<field>, sampling it, moving particles on screen.
const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));

// The server's JSON -> {u, v: Float32Array (south row first, west to east), width, height,
// lon0, lat0, dlon, dlat, global (wraps in longitude)}. Byte 0 is no data (NaN): land under
// currents; values use bytes 1..255.
export function decodeField(p) {
  const raw = Uint8Array.from(atob(p.data), (c) => c.charCodeAt(0));
  const n = p.width * p.height;
  const u = new Float32Array(n);
  const v = new Float32Array(n);
  const du = (p.uMax - p.uMin) / 254;
  const dv = (p.vMax - p.vMin) / 254;
  for (let i = 0; i < n; i++) {
    const bu = raw[2 * i];
    const bv = raw[2 * i + 1];
    u[i] = bu ? p.uMin + (bu - 1) * du : NaN;
    v[i] = bv ? p.vMin + (bv - 1) * dv : NaN;
  }
  return { u, v, width: p.width, height: p.height, lon0: p.lon0, lat0: p.lat0, dlon: p.dlon, dlat: p.dlat,
    global: p.width * p.dlon >= 359 };
}

// [u, v] at a longitude and latitude, interpolated between the four grid points around it;
// null outside the grid. Next to land (cells without data) the water corners are blended on
// their own, so particles run up to the coast; only where all four are land is there none.
export function sampleField(f, lon, lat) {
  const y = (lat - f.lat0) / f.dlat;
  if (!(y >= 0 && y <= f.height - 1)) return null;
  let x = (lon - f.lon0) / f.dlon;
  if (f.global) x = ((x % f.width) + f.width) % f.width;
  else if (!(x >= 0 && x <= f.width - 1)) return null;
  const x0 = Math.floor(x);
  const y0 = Math.floor(y);
  const x1 = f.global ? (x0 + 1) % f.width : Math.min(x0 + 1, f.width - 1);
  const y1 = Math.min(y0 + 1, f.height - 1);
  const fx = x - x0;
  const fy = y - y0;
  const corners = [
    [y0 * f.width + x0, (1 - fx) * (1 - fy)],
    [y0 * f.width + x1, fx * (1 - fy)],
    [y1 * f.width + x0, (1 - fx) * fy],
    [y1 * f.width + x1, fx * fy],
  ];
  let weight = 0;
  let u = 0;
  let v = 0;
  for (const [i, w] of corners) {
    if (Number.isNaN(f.u[i]) || Number.isNaN(f.v[i]) || w === 0) continue;
    weight += w;
    u += f.u[i] * w;
    v += f.v[i] * w;
  }
  return weight > 1e-9 ? [u / weight, v / weight] : null;
}

// The area to ask a regional field for (currents): the view padded by a quarter on each side
// and rounded out to whole degrees, as [w, s, e, n]; tooWide past MAX_REGION_DEG (the server's
// MAX_SPAN_DEG in ocean/particles.py).
export const MAX_REGION_DEG = 40;
export function regionFor({ west, south, east, north }) {
  const padX = (east - west) / 4;
  const padY = (north - south) / 4;
  const bbox = [
    Math.max(-180, Math.floor(west - padX)), Math.max(-90, Math.floor(south - padY)),
    Math.min(180, Math.ceil(east + padX)), Math.min(90, Math.ceil(north + padY)),
  ];
  return { bbox, tooWide: bbox[2] - bbox[0] > MAX_REGION_DEG || bbox[3] - bbox[1] > MAX_REGION_DEG };
}

// Screen <-> [lng, lat] for an unrotated Web Mercator view of `bounds` drawn at width x height.
export function viewTransform({ west, south, east, north }, width, height) {
  const my = (lat) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
  const top = my(north);
  const span = top - my(south);
  return {
    toLngLat: (x, y) => [west + (x / width) * (east - west), (360 / Math.PI) * Math.atan(Math.exp(top - (y / height) * span)) - 90],
    toScreen: (lng, lat) => [((lng - west) / (east - west)) * width, ((top - my(lat)) / span) * height],
  };
}

// One animation step: a particle's screen position moved by the flow (y grows downward).
export function step([x, y], [u, v], speed) {
  return [x + u * speed, y - v * speed];
}

// The legend stop ({min, max, colors}) for a speed.
export function speedColor(speed, { min, max, colors }) {
  const t = clamp((speed - min) / (max - min), 0, 1);
  return colors[Math.round(t * (colors.length - 1))];
}

// How many particles for a canvas of this size.
export function particleCount(width, height) {
  return Math.round(clamp((width * height) / 900, 300, 3000));
}

// "1 Dec 21:00 UTC" for a field's valid time (ISO 8601, UTC).
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export function fieldTimeLabel(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso ?? "");
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[4]}:${m[5]} UTC` : "";
}
