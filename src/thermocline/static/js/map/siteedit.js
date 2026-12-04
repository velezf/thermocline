// Decisions for adding and editing sites from the home map (PATCH/DELETE /api/sites/<id>,
// POST /api/sites; docs/api.md). DOM-free so node --test can run it.
import { SITE_KINDS } from "./format.js";

const round6 = (v) => Math.round(v * 1e6) / 1e6;
const onMap = (lat, lon) => Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;

export const NOT_YOURS = "Only the person who added this shared site, or an admin, can change its name, kind or place. Your wishlist and notes are yours.";

// {ok: true, patch} with only the changed fields, or {ok: false, error}.
// `form` = {name, kind, wishlist (bool), notes, lat, lon, area?, country?}; `site` = a Site row.
// On a site that is not `editable` (ADR 0055) only the wishlist and notes may change.
export function siteChanges(site, form) {
  const name = (form.name ?? "").trim();
  if (!name) return { ok: false, error: "Give the site a name" };
  if (!SITE_KINDS.includes(form.kind)) return { ok: false, error: `Kind must be one of ${SITE_KINDS.join(", ")}` };
  if (!onMap(form.lat, form.lon)) return { ok: false, error: "That position is off the map" };
  const patch = {};
  if (name !== site.name) patch.name = name;
  if (form.kind !== site.kind) patch.kind = form.kind;
  if (Boolean(form.wishlist) !== Boolean(site.wishlist)) patch.wishlist = Boolean(form.wishlist);
  if ((form.notes ?? "") !== (site.notes ?? "")) patch.notes = form.notes ?? "";
  for (const key of ["area", "country"]) {
    const v = (form[key] ?? "").trim();
    if (key in form && v !== (site[key] ?? "")) patch[key] = v;
  }
  const lat = round6(form.lat);
  const lon = round6(form.lon);
  if (lat !== round6(site.lat) || lon !== round6(site.lon)) Object.assign(patch, { lat, lon });
  if (site.editable === false && Object.keys(patch).some((k) => k !== "wishlist" && k !== "notes")) {
    return { ok: false, error: NOT_YOURS };
  }
  return { ok: true, patch };
}

export function deleteQuestion(name, diveCount) {
  if (!diveCount) return `Delete ${name}? No dives use it.`;
  const dives = diveCount === 1 ? "1 dive goes" : `${diveCount} dives go`;
  return `Delete ${name}? Its ${dives} back to the inbox to be placed again.`;
}

// POST /api/sites body for a site added from the map; throws with a message to show. A site
// is shared unless kept private (ADR 0055).
export function newSiteBody({ name, lat, lon, kind = "reef", wishlist = true, keepPrivate = false }) {
  const clean = (name ?? "").trim();
  if (!clean) throw new Error("Give the site a name");
  if (!onMap(lat, lon)) throw new Error("That position is off the map");
  const body = { name: clean, lat: round6(lat), lon: round6(lon), kind, wishlist: Boolean(wishlist) };
  if (keepPrivate) body.visibility = "private";
  return body;
}
