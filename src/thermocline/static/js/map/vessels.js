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

// The ship-tracking indicator: GET /api/ais/status (state: off | idle | connecting |
// retrying | waiting | live, docs/api.md) -> {tone: live | wait | warn | off, label, detail},
// or null when the Ships layer is switched off.
export function shipStatusView(status, { on = true, zoom = 0, minZoom = 6 } = {}) {
  if (!status) return { tone: "off", label: "Ships unavailable", detail: "The ship relay didn't answer." };
  if (!status.enabled) {
    return { tone: "off", label: "Ships off", detail: "Add an AISSTREAM_API_KEY to the server's .env to see live ships." };
  }
  if (!on) return null;
  if (zoom < minZoom) return { tone: "wait", label: "Ships: zoom in", detail: `Zoom in to level ${minZoom} to watch ships here.` };
  switch (status.state) {
    case "live":
      return { tone: "live", label: `Ships live · ${status.vessels}`,
        detail: `AISStream is sending ship positions; the last came ${status.last_message_s} s ago.` };
    case "waiting":
      return { tone: "wait", label: "Ships connected",
        detail: "Connected to AISStream, but no ship positions in the last 2 minutes (or none in this area)." };
    case "retrying":
      return { tone: "warn", label: "Ships retrying",
        detail: `AISStream didn't answer (${status.error ?? "no reason given"}). `
          + (status.retry_in_s != null ? `Trying again in ${status.retry_in_s} s.` : "Trying again now.") };
    case "connecting":
      return { tone: "wait", label: "Ships connecting…", detail: "Connecting to AISStream." };
    default:
      return { tone: "wait", label: "Ships starting…", detail: "Starting to watch this area." };
  }
}
