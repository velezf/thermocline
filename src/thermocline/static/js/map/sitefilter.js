// Which of your sites show on the map (overlays.js) for the "Dived" and "Wishlist" toggles:
// a filter for the dots and one for the halos under dived sites. Pure, so node --test can
// check them.
export const DIVED = [">", ["coalesce", ["get", "dive_count"], 0], 0];

// Matches no site, as an expression. Not ["==", 1, 0]: MapLibre reads a comparison without
// array operands as the legacy filter syntax, which wants a property name first, rejects it
// and keeps the layer's old filter (the halos stayed drawn).
export const NO_SITES = ["boolean", false];

export function siteFilters({ dived = true, wishlist = true } = {}) {
  const shown = [];
  if (dived) shown.push(DIVED);
  if (wishlist) shown.push(["!", DIVED]);
  return {
    sites: shown.length ? ["any", ...shown] : NO_SITES,
    halo: dived ? DIVED : NO_SITES,
  };
}
