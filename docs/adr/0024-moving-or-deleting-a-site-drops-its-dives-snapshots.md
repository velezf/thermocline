# 0024: Moving a site more than 1 km, or deleting it, drops its dives' conditions snapshots

Status: accepted, 2026-11-30

## Decision

- `PATCH /api/sites/<id>` that moves the site farther than `SNAPSHOT_MOVE_M` (1 km,
  `src/thermocline/api/sites.py`) deletes the conditions snapshots of every dive at that
  site, in the same transaction. Renaming, re-kinding, notes, the wishlist flag and moves
  of 1 km or less keep them; a refused (400) patch changes nothing.
- `DELETE /api/sites/<id>` deletes its dives' snapshots as it sends the dives back to the
  inbox (`site_id` null).
- The home map's site panel now edits a site (name, kind, wishlist, notes), moves it by
  dragging a pin, and deletes it after an in-panel confirmation that says how many dives
  go back to the inbox; "+ Add a site" drops a new one (wishlist by default).
  Contract: `docs/api.md`.

This extends ADR 0021, which listed site moves as not handled ("revisit if sites are
edited by large distances"). A Move pin control makes a large move one drag away, such as
turning a mistaken "Molasses Reef" into the quarry it really was.

## Alternatives

- Drop snapshots on any position change: a pin nudged by tens of metres stays in the same
  satellite grid cell (MUR SST is about 1 km, Coral Reef Watch 5 km), so its values
  would not change; re-capture costs about 20 s per dive.
- Never drop them: the sheet would show another place's conditions after a large move.
- Keep snapshots of a deleted site's dives: the dive sheet shows a stored snapshot even
  for an unplaced dive, so it would show conditions for a place the dive no longer has.

## Evidence

- Tests in `tests/test_api_sites.py`: `test_moving_a_site_far_drops_its_dives_snapshots`,
  `test_nudging_or_renaming_a_site_keeps_snapshots`, `test_refused_site_patch_keeps_snapshots`,
  `test_deleting_a_site_drops_its_dives_snapshots`; UI decisions in
  `static/js/map/siteedit.js` with `tests/js/map-ui/siteedit.test.mjs`.

## Consequences

- After a large move, `flask capture-conditions --missing` (or the sheet's button)
  refills the snapshots for the new position.
