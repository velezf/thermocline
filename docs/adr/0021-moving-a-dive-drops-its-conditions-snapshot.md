# 0021: Moving a dive to another site drops its conditions snapshot

Status: accepted, 2026-11-30

## Decision

- When `POST /api/dives/<id>/site` or `POST /api/dives/site-bulk` gives a dive a
  **different** site, its `conditions_snapshot` row is deleted in the same transaction
  (`_drop_snapshots_of_moved` in `src/thermocline/api/sites.py`). Re-assigning the same
  site, or a request that fails (such as a refused `409 nearby`), keeps it.
- The sheet then offers "Capture ocean conditions" again, and
  `flask capture-conditions --missing` picks the dive up, so the next snapshot describes
  the new place.
- Changing a dive's site starts from the sheet: "Change site" opens the inbox picker
  focused on that dive (`/inbox?dive=<id>`, contract in `docs/api.md`, Pages).

This settles the consequence ADR 0014 left open ("a wrong snapshot, for example after
moving a dive to another site, needs a re-capture"). ADR 0014 still holds: a snapshot is
fixed for its place and day; this ADR says what happens when the place changes.

## Alternatives

- Keep the old snapshot: the sheet would show the old place's sea temperature, current
  and bleaching as this dive's conditions (seen 2026-11-30: quarry dives placed at
  Molasses Reef while testing kept Molasses' 84.6 °F after being moved).
- Keep it but flag it as stale: needs the snapshot's position stored and a comparison
  rule (how far is "moved"?), for a value that is cheap to fetch again.
- Re-capture automatically on a move: the site route would call ERDDAP (about 20 s per
  dive) inside the request and need the network.
- Also drop snapshots when a site itself is moved (`PATCH /api/sites/<id>` with new
  lat/lon): not done; small corrections stay within a satellite grid cell. Revisit if
  sites are edited by large distances.

## Evidence

- Tests in `tests/test_api_sites.py`: `test_moving_a_dive_drops_its_conditions_snapshot`,
  `test_moving_a_dive_to_a_new_site_drops_its_snapshot`,
  `test_reassigning_the_same_site_keeps_the_snapshot`,
  `test_refused_nearby_move_keeps_the_snapshot`,
  `test_bulk_move_drops_snapshots_only_for_dives_that_moved`.
- The snapshot is derived data: `sources_json` names the dataset and query for every
  value, so nothing typed by Frank is lost.

## Consequences

- `thermocline.api` writes to `conditions_snapshot`, a table whose routes
  `thermocline.ocean` owns; the rule lives in the one place a dive's site changes.
