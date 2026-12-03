// The reader's place on the logbook list across a reload (after Combine, a batch edit, Add to
// trip or course): the first row still in view and its offset from the top of the window,
// found again afterwards by any of its dives, so a row absorbed into a combination still
// counts. Pure: rows are {diveIds, top, bottom}, measured relative to the viewport.

// Before the reload: the first row whose bottom is still in view, plus the scroll position as
// a fallback.
export function placeOf(rows, scrollY) {
  const row = rows.find((r) => r.bottom > 0);
  return row ? { diveIds: row.diveIds, top: row.top, y: scrollY } : { diveIds: [], top: 0, y: scrollY };
}

// After it: the scroll position that puts the row holding any of those dives back at the same
// offset; else the old scroll position.
export function scrollFor(place, rows, scrollY) {
  const ids = new Set(place.diveIds);
  const row = rows.find((r) => r.diveIds.some((id) => ids.has(id)));
  return row ? scrollY + row.top - place.top : place.y;
}
