// Site areas (ADR 0033) and editing a site on the sites page (ADR 0039): the requests for
// selected sites. Pure.
import { siteChanges } from "../map/siteedit.js";

// form {area} + selected site ids + the named areas [{area, country}] -> the body for
// POST /api/sites/area. An existing area (any case) keeps its spelling and brings its
// country, so the sites join it; a new area is sent as typed and each site keeps its country.
export function areaRequest(form, picked, areas) {
  const area = String(form.area ?? "").trim();
  if (!area) throw new Error("Name the area.");
  if (!picked.length) throw new Error("Select a site first.");
  const known = areas.find((a) => a.area.toLowerCase() === area.toLowerCase());
  return known
    ? { site_ids: [...picked], area: known.area, country: known.country }
    : { site_ids: [...picked], area };
}

// Edit works on one site: the selected site when exactly one is selected, else null.
export function siteToEdit(picked, sites) {
  if (picked.length !== 1) return null;
  return sites.find((s) => s.id === picked[0]) ?? null;
}

// The site form ({name, kind, area, country, wishlist, notes}) -> {ok, patch} for
// PATCH /api/sites/<id> with only the changed fields, or {ok: false, error}. The position
// never changes here (moving a site is done on the map). A known area (any case) keeps its
// spelling and, unless the country was changed by hand, brings its country, as Set area does.
export function siteEditRequest(site, form, areas) {
  let area = String(form.area ?? "").trim();
  let country = String(form.country ?? "").trim();
  const known = areas.find((a) => a.area.toLowerCase() === area.toLowerCase());
  if (area && known) {
    area = known.area;
    if (country === (site.country ?? "")) country = known.country;
  }
  return siteChanges(site, { ...form, area, country, lat: site.lat, lon: site.lon });
}
