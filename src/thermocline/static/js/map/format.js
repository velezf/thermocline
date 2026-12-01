// Labels for dives, POIs, sites and vessels. Unit conversion goes through units.js only.
import { fmt } from "../units.js";

export function diveTitle(dive) {
  return dive.dive_number != null ? `Dive #${dive.dive_number}` : "Dive";
}

export function diveStats(dive, units) {
  const parts = [];
  if (dive.max_depth_m != null) parts.push(fmt.depth(dive.max_depth_m, units));
  if (dive.duration_s != null) parts.push(fmt.duration(dive.duration_s));
  if (dive.min_temp_c != null) parts.push(fmt.temp(dive.min_temp_c, units));
  return parts.join(" · ");
}

export function distanceLabel(m) {
  if (m == null || Number.isNaN(m)) return "";
  return m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(1)} km`;
}

// POI kinds (schema.sql `poi.kind`). Colours are base.css theme variable names.
export const POI_KINDS = {
  divespot: { label: "Dive spot", plural: "Dive spots", color: "--danger", defaultOn: true },
  wreck: { label: "Wreck", plural: "Wrecks", color: "--foam", defaultOn: true },
  dive_shop: { label: "Dive shop", plural: "Dive shops", color: "--shallow", defaultOn: true },
  obstruction: { label: "Obstruction", plural: "Obstructions", color: "--muted", defaultOn: false },
};

export function poiKindLabel(kind) {
  return POI_KINDS[kind]?.label ?? "Place";
}

// Site kinds from schema.sql `site.kind`.
export const SITE_KINDS = ["reef", "wreck", "shore", "wall", "quarry", "spring", "other"];

// A dive shop is somewhere to dive with, not somewhere to dive: no "Want to dive" (ADR 0043).
export const poiCanBeASite = (kind) => kind !== "dive_shop";

export function poiKindToSiteKind(kind) {
  return kind === "wreck" || kind === "obstruction" ? "wreck" : "other";
}

// AIS speeds arrive in knots already (docs/api.md `sog_kn`).
export function knots(kn) {
  return kn == null || Number.isNaN(kn) ? "—" : `${kn.toFixed(1)} kn`;
}

export function coords(lat, lon) {
  const ns = lat >= 0 ? "N" : "S";
  const ew = lon >= 0 ? "E" : "W";
  return `${Math.abs(lat).toFixed(4)}° ${ns}, ${Math.abs(lon).toFixed(4)}° ${ew}`;
}
