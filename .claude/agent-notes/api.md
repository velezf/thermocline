# Agent notes: api stream

## Preflight
- Objective: implement every route in `docs/api.md` section "Dives, sites, settings — owner thermocline.api".
- Worktree: `/home/claude/thermocline/.claude/worktrees/api`, branch `feat/api`.
- Base commit: `b4905473d2f0c935f08b1a9642277e0cb4430890` (verified HEAD at start, clean tree).
- May modify: `src/thermocline/api/`, `tests/test_api_*.py`, `tests/fixtures/api/`, `.claude/agent-notes/api.md`.
- Validation: `uv run pytest -q`, `uv run ruff check .`

## Stream name
api

## Branch
`feat/api`

## Worktree
`/home/claude/thermocline/.claude/worktrees/api`

## Base commit
`b4905473d2f0c935f08b1a9642277e0cb4430890`

## Final commit(s)
- 7a1d534 test(api): dive list, inbox, detail, samples and PATCH contracts
- f5abb99 feat(api): dive list, inbox, detail, samples and PATCH routes
- 661508b test(api): site CRUD, geojson, nearby, dive-site assignment and bulk contracts
- 06d9e04 feat(api): site CRUD, geojson, nearby search, dive-site assignment and bulk
- beb932e test(api): suggest-view reasons and units setting contracts
- 93198fe feat(api): suggest-view and units setting routes
- a481e03 test(api): geocode and reverse via Nominatim on jsonv2 fixtures
- 311698d feat(api): Nominatim geocode and reverse with throttle, cache and network gate
- 403b9f9 fix(api): reject non-finite numbers in request bodies
- (this notes commit)

## Objective
Implement every route in `docs/api.md` "Dives, sites, settings — owner thermocline.api".
All 18 route/method pairs are registered (verified by listing `app.url_map`).

## Files changed
- `src/thermocline/api/__init__.py`: `init_app(app)` registers blueprint `api` (prefix `/api`).
- `src/thermocline/api/blueprint.py`: blueprint, `ApiError` -> `{"error": ...}` handler, body/query validation helpers.
- `src/thermocline/api/dives.py`: list, inbox, detail, samples, PATCH.
- `src/thermocline/api/sites.py`: sites CRUD, geojson, nearby, `POST /dives/<id>/site`, `POST /dives/site-bulk`.
- `src/thermocline/api/geo.py`: haversine (R = 6 371 000 m), `sites_within`.
- `src/thermocline/api/view.py`: suggest-view, settings.
- `src/thermocline/api/nominatim.py`: Nominatim client (injectable session, 1 req/s throttle, LRU cache).
- `src/thermocline/api/geocode.py`: geocode, reverse routes.
- `tests/test_api_dives.py`, `tests/test_api_sites.py`, `tests/test_api_suggest_settings.py`, `tests/test_api_geocode.py`.
- `tests/fixtures/api/nominatim_*.json` (4 handwritten jsonv2-shaped fixtures).

## Tests and checks run
- Each RED step: `uv run pytest -q tests/test_api_<x>.py`, failing on 404/405/NotImplementedError (missing routes), not imports.
- Final: `uv run pytest -q` -> 145 passed (139 api + 6 existing). `uv run ruff check .` -> All checks passed.

## Design decisions
- `Dive` = all `dive` columns (incl. raw `gases_json`) + `site` (all site columns or null) + `gases` (decoded list; `[]` if invalid JSON).
- PATCH: whitelist exactly as in docs; text fields must be strings (null rejected, columns are NOT NULL); `rating` int 0-5 or null; numeric fields finite and >= 0 or null; `trip_id` int of an existing trip or null; empty body -> 400; bools are never numbers. `updated_at` uses the schema's `strftime('%Y-%m-%dT%H:%M:%SZ','now')` format. Assigning a site also bumps `updated_at`.
- `POST /dives/<id>/site`: exactly one of `site_id` / `new_site`; unknown top-level keys -> 400; `force` must be boolean; `site_id` that does not exist -> 404; `site_id: null` rejected (no unassign: not in contract). `new_site` keys: name, lat, lon, kind, poi_id. 409 body: `{"error": "nearby", "nearby": [Site + distance_m]}` nearest first, nothing written.
- Bulk: duplicates in `dive_ids` collapsed; any missing dive id or missing site -> 400 naming the ids, no partial update; `updated` = distinct dives updated.
- The 150 m rule applies only to `POST /api/dives/<id>/site` (where docs/api.md specifies it), NOT to `POST /api/sites`.
- Sites: `kind` validated against the schema comment list (reef|wreck|shore|wall|quarry|other). `wishlist` accepts true/false/0/1, stored and returned as 0/1 (also in geojson). `source` derived: `poi` when `poi_id` set, else `manual`; `poi_id` must exist. PATCH site whitelist = POST fields (name, lat, lon, kind, wishlist, poi_id, notes). DELETE explicitly nulls dive.site_id before deleting (works even without the FK pragma).
- Nearby: SQL latitude-band prefilter then haversine; no longitude filter, so the antimeridian works. `distance_m` rounded to 0.1 m. `radius_m` default 500, must be >= 0.
- suggest-view: trip = closest-in-time dive with a site within ±3 days (julianday on `start_local`), the target dive itself included (so a dive that already has a site opens there); ties by dive id. last_site = site of the most recently dived dive (latest `start_local`), falling back to the most recently created site (`created_at`, then id). world = 20, -40, zoom 2.
- Settings: invalid stored value reads back as default `imperial`; PUT accepts only `{"units": "imperial"|"metric"}`.
- Geocode: `name` = Nominatim `display_name` (disambiguates list entries); `bbox` converted from Nominatim `[minlat,maxlat,minlon,maxlon]` to `[w,s,e,n]` (repo convention); limit 8. Input validated (400) before the network gate (503). Upstream failure/non-2xx/bad JSON/wrong shape -> 502 `{"error": "geocoder unavailable: ..."}`; failures not cached.
- Reverse: zoom 13; label = first present of locality, hamlet, village, town, city, municipality, county, state_district, state, region, country; then `name`, then first part of `display_name`. Nominatim `{"error": "Unable to geocode"}` (open water) -> 200 `{"name": null}`. Cache key rounds to 5 decimals.
- Client injection: `app.extensions["thermocline.api.nominatim"]` (`EXTENSION_KEY`); created lazily with a real `requests.Session` if absent. Throttle and cache take injectable `clock`/`sleep`.

## Assumptions
- Nominatim jsonv2 shape taken from the official docs (Output, Search, Reverse pages via WebFetch): lat/lon strings, boundingbox order, `address` object default-on for reverse, `name`/`addresstype` present. The `{"error": "Unable to geocode"}` body for no-result reverse is from general knowledge; docs only say "an error".

## Known limitations
- NOT verified live: `https://nominatim.openstreetmap.org/search` and `/reverse` (workspace has no OSM access). Tests use handwritten fixtures.
- Blueprint error handlers only cover errors raised inside API views; routing-level 404/405 under `/api/` (e.g. `/api/dives/abc`, wrong method) still return Flask's HTML error pages.
- Throttle/cache are per process (fine for the single-user dev server).

## Unresolved issues
- None blocking. Possible contract clarifications for docs/api.md (owner: orchestrator): (1) status for a nonexistent `site_id` in `POST /api/dives/<id>/site` (implemented 404) vs bulk (implemented 400); (2) geocode `bbox` order `[w,s,e,n]` and `name` = full display name; (3) whether `POST /api/sites` should also apply the 150 m rule (implemented: no).

## Recommended follow-up
- App-wide JSON 404/405 for `/api/*` paths needs a shared handler in `src/thermocline/__init__.py` (shared file; not done here).
- Record the chosen contract clarifications above in docs/api.md.

## Final stream state
COMPLETED
