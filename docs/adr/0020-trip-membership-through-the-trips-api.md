# 0020: Trips group dives; membership is set as a whole through the trips API

Status: accepted, 2026-11-29

Logbook stream merged.

## Decision

- A trip (`trip` table: name, Markdown journal) groups dives through `dive.trip_id`; a
  dive belongs to at most one trip.
- `/api/trips` (owner `thermocline.logbook`) returns `Trip` = trip columns plus
  `dive_ids` in dive time order. Writing `dive_ids` (create or `PATCH`) **replaces** the
  trip's membership and moves those dives out of any other trip. Unknown ids reject the
  whole request with `400 {"error", "missing": [...]}` and nothing is written; unknown
  keys are 400.
- The trip page (`/trips/<id>`) manages membership; the dive sheet does not edit
  `trip_id`.

## Alternatives

- Add/remove endpoints per dive: more routes, and a partial failure would leave a trip
  half-built.
- Trips inferred from dive dates only: Frank's trips are his own grouping; the date
  window is used only to suggest where to place a dive (ADR 0007), not to define a trip.
- A many-to-many table: a dive on two trips has no use in a personal logbook, and the
  schema already has `dive.trip_id`.

## Evidence

- `src/thermocline/logbook/trips.py` module docstring; contract `docs/api.md`
  ("Logbook, journal, trips").
- Tests in `tests/test_logbook_trips_api.py`: `test_patch_dive_ids_replaces_membership`,
  `test_patch_moves_dives_from_another_trip`,
  `test_create_rejects_unknown_dive_ids_and_writes_nothing`.

## Consequences

- `dive.trip_id` has two writers: `PATCH /api/dives/<id>` (owner `thermocline.api`)
  accepts `trip_id`, and the trips API sets it in bulk. Both validate that the trip
  exists; nothing conflicts today, but the contract should name one as the normal path.
- The base navigation has no Trips link yet; the logbook pages carry their own sub-nav
  (logbook notes, unresolved issue 2).
