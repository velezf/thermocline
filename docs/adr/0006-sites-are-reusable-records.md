# 0006: Sites are reusable place records that dives point to; wishlist is a flag on the same record

Status: accepted, 2026-11-29

## Decision

- A `site` row is a named place (lat/lon, kind, notes). Dives reference it through
  `dive.site_id`; many dives share one site. Deleting a site keeps its dives and sets
  their `site_id` to null.
- "Want to dive" is `site.wishlist` on the same table, so a wishlist site becomes a dived
  site the moment a dive points at it, with no copy or migration.
- A site may come from a point of interest: `site.poi_id` links to `poi`, and the API
  sets `site.source` to `poi` (else `manual`). The POI stays separately refreshable.
- Placing a dive on a **new** site (`POST /api/dives/<id>/site` with `new_site`) is
  refused with `409 {"error": "nearby", ...}` when an existing site lies within
  `NEARBY_RULE_M` (`src/thermocline/api/sites.py`), listing the candidates nearest
  first, unless the client sends `force: true`. The rule applies only to that route, not
  to `POST /api/sites`, which is the deliberate "create this anyway" path.
- Distances are haversine on a mean Earth radius (`src/thermocline/api/geo.py`), with a
  latitude-band prefilter only, so searches work across the antimeridian.

## Alternatives

- Lat/lon stored on each dive: every dive at the same reef becomes its own point, and
  renaming a site means editing every dive.
- A separate wishlist table: the same place would exist twice once dived.
- Silently snap a new pin to a nearby site: hides a real choice (two distinct sites can
  be close together); the 409 lets the UI ask "same as X?".
- Apply the nearby rule in `POST /api/sites` too: blocks deliberate creation; left out
  (api notes, unresolved issue 3).

## Evidence

- Table definitions in `src/thermocline/schema.sql` (`site`, `dive.site_id` with
  `ON DELETE SET NULL`); route contract in `docs/api.md`.
- Tests in `tests/test_api_sites.py`: `test_assign_new_site_nearby_conflict`,
  `test_assign_new_site_nearby_force`, `test_create_site_does_not_apply_nearby_rule`,
  `test_delete_site_keeps_dives`, `test_nearby_across_antimeridian`,
  `test_create_site_full` (POI link).
- Product goal from planning: one map showing both where Frank has dived and where he
  wants to dive next (2026-11-29 planning conversation).
- In the map-ui stream (in progress), `interpretSiteResponse` in
  `static/js/map/placing.js` turns the 409 into a "Same as <site>?" prompt.
