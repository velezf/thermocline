// Live ships: merge AIS features (GET /api/ais/vessels, SSE /api/ais/stream event `vessel`)
// into a store keyed by MMSI and turn it into GeoJSON for the map.

export function createVesselStore() {
  return new Map();
}

const validPoint = (f) =>
  f?.geometry?.type === "Point" &&
  Array.isArray(f.geometry.coordinates) &&
  Number.isFinite(f.geometry.coordinates[0]) &&
  Number.isFinite(f.geometry.coordinates[1]);

// Returns true when the store changed. Older reports than the one held are ignored.
export function mergeVessel(store, feature, nowMs) {
  const mmsi = feature?.properties?.mmsi;
  if (mmsi == null || !validPoint(feature)) return false;
  const held = store.get(mmsi);
  const incoming = Date.parse(feature.properties.updated);
  if (held) {
    const current = Date.parse(held.properties.updated);
    if (!Number.isNaN(current) && !Number.isNaN(incoming) && incoming < current) return false;
  }
  store.set(mmsi, { ...feature, _seen: nowMs });
  return true;
}

export function mergeCollection(store, fc, nowMs) {
  let n = 0;
  for (const f of fc?.features ?? []) if (mergeVessel(store, f, nowMs)) n++;
  return n;
}

export function pruneVessels(store, nowMs, maxAgeMs) {
  let removed = 0;
  for (const [mmsi, f] of store) {
    if (nowMs - f._seen > maxAgeMs) {
      store.delete(mmsi);
      removed++;
    }
  }
  return removed;
}

// AIS heading 511 means "not available"; fall back to course over ground.
const validHeading = (h) => Number.isFinite(h) && h >= 0 && h < 360;

export function vesselsToGeoJSON(store) {
  const features = [];
  for (const f of store.values()) {
    const p = f.properties;
    const rotation = validHeading(p.heading_deg) ? p.heading_deg : Number.isFinite(p.cog_deg) ? p.cog_deg : 0;
    features.push({ type: "Feature", geometry: f.geometry,
      properties: { ...p, rotation, moving: (p.sog_kn ?? 0) >= 0.5 } });
  }
  return { type: "FeatureCollection", features };
}

export function parseVesselEvent(data) {
  try {
    const f = JSON.parse(data);
    return f?.properties?.mmsi != null && validPoint(f) ? f : null;
  } catch {
    return null;
  }
}
