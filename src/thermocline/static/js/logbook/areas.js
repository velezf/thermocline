// Site areas (ADR 0033): the "Set area" request for selected sites. Pure.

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
