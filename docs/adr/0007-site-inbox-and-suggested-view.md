# 0007: Unplaced dives wait in a site inbox; the picker opens where the trip already is

Status: accepted, 2026-11-29

## Decision

- Every imported dive starts without a site (ADR 0005). `GET /api/dives/inbox` lists
  dives with no site, oldest first, and the `/inbox` page (owner `thermocline.web`) is a
  list plus a picker map. `POST /import` redirects there when any new dive lacks a site.
- Placement is Google-Maps style: search a place, a POI or an existing site, or drop a
  pin, then assign; `POST /api/dives/site-bulk` places a selection at once (all or
  nothing: an unknown dive id changes nothing).
- `GET /api/suggest-view?dive_id=` tells the picker where to open:
  `trip` when a dive within `TRIP_WINDOW_DAYS` either side already has a site (the
  closest in time wins, the target dive included), else `last_site` (site of the most
  recently dived dive, then the newest site), else `world`. Zooms and the world view are
  constants in `src/thermocline/api/view.py`.

## Alternatives

- Ask for the site at import time: 78 dives in one upload would mean 78 prompts.
- Guess sites from Shearwater's free-text `Location`/`Site`: kept only as hints in
  `source_location`/`source_site` (`schema.sql`: "never authoritative").
- Always open the picker at the last site used: wrong for the first dive of a new trip
  when earlier trip dives are already placed; trip proximity is the stronger signal.

## Evidence

- Frank's Peregrine logs carry no position; all 78 dives of his export import with
  `site_id` null and `POST /import` redirected to `/inbox`
  (`.claude/agent-notes/shearwater-import.md`, end-to-end run).
- Window and fallback order: `src/thermocline/api/view.py`;
  `test_suggest_trip_window_is_three_days`, `test_suggest_dive_with_own_site_opens_there`,
  `test_suggest_last_site_falls_back_to_newest_created`, `test_suggest_world_when_no_sites`
  in `tests/test_api_suggest_settings.py`; `test_bulk_missing_dive_no_partial_update` in
  `tests/test_api_sites.py`.
- Planning goal (2026-11-29): site placement must be "Google-Maps easy": zoom in, drop a
  pin or pick a POI, and the dive uses it.
