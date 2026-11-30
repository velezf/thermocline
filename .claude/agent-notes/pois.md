# Stream: pois

## Preflight report

- Objective: points of interest (dive spots, wrecks, obstructions, dive shops) from open
  data for the "where should I dive next" map and the site picker.
- Branch: `feat/pois`
- Worktree: `/home/claude/thermocline/.claude/worktrees/pois`
- Base commit: `b4905473d2f0c935f08b1a9642277e0cb4430890` (main)
- Contract: `docs/api.md` "Points of interest — owner thermocline.pois"; table `poi` in
  `src/thermocline/schema.sql` (upsert by `(source, source_ref)`).
- Files I may modify: `src/thermocline/pois/`, `tests/test_pois_*.py`,
  `tests/fixtures/pois/`, `.claude/agent-notes/pois.md`.
- Validation: `uv run pytest -q`, `uv run ruff check .`

## Branch / worktree / base
`feat/pois` at `/home/claude/thermocline/.claude/worktrees/pois`, base `b4905473`.

## Final commit(s)
- d48f1e2 test(pois): GET /api/pois bbox, kinds, q search and cap
- 1c4451b feat(pois): GET /api/pois reads the local poi table
- 2e0f8c4 test(pois): Overpass, NOAA ENC Direct and Wikidata source clients
- 1c9a535 feat(pois): Overpass, NOAA ENC Direct and Wikidata source clients
- e052ef9 test(pois): POST /api/pois/fetch and fetch-pois CLI
- f2a5078 feat(pois): POST /api/pois/fetch and flask fetch-pois
- 9109e1a refactor(pois): dedicated InvalidRequest for fetch validation
- 77b235b refactor(pois): keep connection error reports short
- (this notes file is the last commit)

## Files changed
- `src/thermocline/pois/__init__.py`: `init_app(app)` registers blueprint + `fetch-pois`.
- `src/thermocline/pois/routes.py`: `GET /api/pois`, `POST /api/pois/fetch`.
- `src/thermocline/pois/cli.py`: `flask fetch-pois --bbox w,s,e,n [--source X ...]`.
- `src/thermocline/pois/fetch.py`: request validation, per-source isolation, upsert.
- `src/thermocline/pois/store.py`: upsert and query of `poi`, GeoJSON features.
- `src/thermocline/pois/bbox.py`: bbox parsing/validation, Overpass 4x4 degree limit.
- `src/thermocline/pois/http.py`: User-Agent, `SourceError`, JSON requests.
- `src/thermocline/pois/osm.py`, `noaa.py`, `wikidata.py`: source clients.
- `tests/test_pois_api.py`, `tests/test_pois_sources.py`, `tests/test_pois_fetch.py`.
- `tests/fixtures/pois/*.json` (provenance below).

## Tests and checks run
- `uv run pytest -q` -> 63 passed (6 pre-existing + 57 pois).
- `uv run ruff check .` -> All checks passed.
- Each RED step was run and failed on assertions/NotImplementedError (not import errors)
  before the matching GREEN commit.
- Live end-to-end smoke (temp DB, `NETWORK_ENABLED` true): `POST /api/pois/fetch` for
  bbox -80.45,24.95,-80.25,25.15, all sources -> 200,
  `fetched: {noaa: 20}`, `errors` for osm and wikidata (proxy 403 from this workspace),
  proving one failing source does not fail the others; `GET /api/pois` then served 13
  wrecks.

## Verified live vs NOT verified live
Verified live (2026-11-29, from this workspace via curl and the smoke run):
- `https://encdirect.noaa.gov/arcgis/rest/services/encdirect?f=json` (service list).
- `.../enc_coastal/MapServer/layers` and `.../enc_approach/MapServer/layers` (also
  harbour, general): layer ids and field names. Used: approach 39 `Approach.Wreck_point`,
  36 `Approach.Obstruction_point`; coastal 33 `Coastal.Wreck_point`, 30
  `Coastal.Obstruction_point`. maxRecordCount 1000, pagination supported, SR 4326.
- `/query` with envelope geometry, `outFields=OBJNAM,CATWRK|CATOBS,VALSOU,WATLEV,INFORM,
  DSNM,SORDAT`, `resultOffset`/`resultRecordCount`, `f=json`; `exceededTransferLimit`
  paging; the HTTP-200 `{"error": {...}}` body for invalid parameters (approach layers
  have no OBJECTID field, so asking for it errors).
- VALSOU is metres: the Spiegel Grove (25.0667 N, 80.3117 W) has VALSOU 18.2-19.2,
  matching its charted ~60 ft least depth.

NOT verified live (built from documentation; the hosts are blocked here):
- Overpass API `POST https://overpass-api.de/api/interpreter` (form field `data`), the
  query text, the `out center tags` response shape, and the `remark` runtime-error
  convention. OSM tag semantics checked against the OSM wiki `Tag:sport=scuba_diving`.
- Wikidata SPARQL `GET https://query.wikidata.org/sparql?query=...&format=json`: the
  `wikibase:box` corners, `wdt:P31/wdt:P279* wd:Q852190`, `P18` image, the en.wikipedia
  `schema:about` article, the `wikibase:label` fallback to the Q-id, and especially the
  depth via `p:P4511/psn:P4511/wikibase:quantityAmount` (property choice "vertical depth"
  and normalisation unverified).
- The old `gis.charttools.noaa.gov/.../public_wrecks/Wrecks_And_Obstructions/MapServer`
  returned an ArcGIS "could not access any server machines" error page; not used.

Fixture provenance (`tests/fixtures/pois/`):
- `noaa_approach_wreck_p0..p2.json`, `noaa_approach_obstruction_p0..p2.json`: recorded
  live, approach layers 39/36, bbox -80.45,24.95,-80.25,25.15, page size 3.
- `noaa_coastal_wreck_keys.json`, `noaa_coastal_obstruction_keys.json`: recorded live,
  coastal 33/30, bbox -80.45,25.0,-80.3,25.15 (two cells charting Spiegel Grove; empty).
- `noaa_coastal_wreck_named_ak.json`: recorded live, coastal 33, `OBJNAM IS NOT NULL`.
- `noaa_error_400.json`: recorded live error body.
- `overpass_keylargo.json`, `overpass_runtime_error.json`, `wikidata_keylargo.json`:
  handwritten to the documented formats (ids invented).

## Design decisions
- Session injection: `app.config["POIS_SESSION"]` (any object with
  `request(method, url, **kw)`); otherwise a `requests.Session` with User-Agent
  `thermocline/0.1 (personal dive log)`. The UA header is also sent per request so an
  injected session cannot drop it.
- NOAA source: ENC Direct (AWOIS/public_wrecks retired). Queries approach + coastal
  bands; harbour/general skipped (harbour is port-scale, general too coarse). ENC
  features are rarely named (`OBJNAM` mostly null), so most NOAA POIs are unnamed.
- NOAA `source_ref` = `<kind>:<lat 5dp>,<lon 5dp>`: ENC Direct has no stable id
  (OBJECTID absent on approach layers, changes on rebuilds). The same wreck charted in
  several cells/bands is merged within 30 m (approach first, so its record wins; missing
  name/depth/description are filled from duplicates). Kind from the layer;
  description = category (truncated S-57 text expanded) + water level (WATLEV) + INFORM
  + source ENC cell and date. `url` null (no stable per-feature page).
- OSM: `amenity=dive_centre` or `shop=scuba_diving` -> dive_shop; `sport=scuba_diving`
  -> divespot (wreck if `historic=wreck`); without `scuba_diving:divespot=yes`, clubs,
  buildings, offices and pools/sports centres are skipped as facilities. Depth from
  `scuba_diving:maxdepth`, falling back to `scuba_diving:depth`; units m/ft parsed.
  `source_ref` = `<type>/<id>`; url = osm.org element page. Dive shops' website is added
  to the description.
- Wikidata: one record per item (extra rows for multiple images ignored); description =
  item description, en.wikipedia article URL, image URL; LIMIT 5000.
- `GET /api/pois`: no network. Bbox crossing the antimeridian (w > e) is supported;
  `q` uses `instr(lower(name), lower(q))` so `%`/`_` match literally; with `q` results
  rank prefix matches first, then shorter names; cap 20. Without `q`: cap 2000, named
  features first. Unknown `kinds` -> 400. Missing bbox without `q` -> 400.
- `POST /api/pois/fetch`: validates before any request (bbox list of 4 numbers, w <= e,
  known sources, Overpass 4 x 4 degree limit only when `osm` is requested) -> 400.
  Response `{"fetched": {...}}`, plus `"errors": {source: message}` when any source
  failed (additive to the contract). If every source fails: 502 with `fetched: {}`,
  `errors`, and `error: "all sources failed"`. NOAA paging capped at 50 pages per layer.
- CLI prints `<source>: <n>` or `<source>: error: <msg>`; exits 1 if network disabled or
  all sources failed; bad bbox is a usage error (exit 2).

## Assumptions
- NOAA ENC soundings (VALSOU) are metres (checked against a known wreck, see above).
- `fetched[source]` counts records upserted (inserted or updated), after merging.

## Known limitations
- NOAA data is US waters only, and ENC Direct notes some US chart data is unavailable.
- Fetch requests run sequentially inside the HTTP request (Overpass/SPARQL can take up
  to the 90 s timeout); there is no background job.
- Records that vanish upstream are never deleted locally.
- NOAA position-based refs: if NOAA moves a charted position, refetching adds a new row
  and leaves the old one.

## Unresolved issues
- `docs/api.md` documents `POST /api/pois/fetch` as `{"fetched": {source: n}}` only.
  Proposed contract addition (not made; shared file): "On partial failure the body also
  carries `"errors": {source: message}`; if every source fails the status is 502 with
  `"error": "all sources failed"`."

## Recommended follow-up
- When Overpass and Wikidata are reachable, run `flask fetch-pois --bbox
  -80.45,24.95,-80.25,25.15` and record real responses over the handwritten fixtures;
  confirm the Wikidata depth property.
- Consider a "Fetch POIs for this view" button in the map UI (thermocline.web).

## Final stream state
COMPLETED
