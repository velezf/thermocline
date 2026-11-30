# Stream: adrs

## Preflight report
- Objective: write the Architecture Decision Records for everything scoped so far
  (docs/adr/0003 onward) plus an index `docs/adr/README.md`. Documentation stream: no TDD;
  every claim checked against code, tests, agent notes, fixtures or a cited source.
- Worktree: `/home/claude/thermocline/.claude/worktrees/adrs`
- Branch: `docs/adrs`
- Base commit: `0ef57d20d2a5a203deca7c00ef3435f68f444515` (main with api, ais,
  shearwater-import, pois merged; verified HEAD and clean tree at start)
- May modify: `docs/adr/0003-*.md` onward, `docs/adr/README.md`, this notes file. Not
  0001/0002, not any other file. Running streams (ocean, map-ui, logbook) read-only.
- Validation: `uv run pytest -q`, `uv run ruff check .` (unchanged code; sanity only),
  `git diff --name-only <base>..HEAD` limited to `docs/adr/` + this file.

## Stream name
adrs

## Branch
`docs/adrs`

## Worktree
`/home/claude/thermocline/.claude/worktrees/adrs`

## Base commit
`0ef57d20d2a5a203deca7c00ef3435f68f444515`

## Final commit(s)
- f15b78f docs(adr): feature packages, SI storage, import rules, sites and inbox
- f8faa21 docs(adr): geocoding, JSON errors, network gate, personal data
- a6eff1b docs(adr): POI sources and AIS relay
- a3678de docs(adr): conditions snapshot and ocean data sources (proposed)
- 1dc0b81 docs(adr): front-end delivery and basemap (proposed)
- d4b5e29 docs(adr): logbook sheet, journals and trips; ADR index
- (this notes commit)

## Objective
See preflight.

## Files changed
`docs/adr/0003` to `0020` (18 new ADRs), `docs/adr/README.md`, this file.

## Tests and checks run
- `THERMOCLINE_LIBDC=/home/claude/vendor/libdc-install/lib/libdivecomputer.so uv run pytest -q`
  at base: 330 passed. `uv run pytest -q` at the end (no libdc): 310 passed, 20 skipped.
- `uv run ruff check .`: All checks passed.
- `git diff --name-only 0ef57d2..HEAD`: only `docs/adr/*` (and this file).
- Every ADR is 33-55 lines.

## Design decisions
- Accepted vs proposed: accepted where the code or contract is on `main` (0003-0014) or
  the stream has merged (logbook: 0018-0020, per orchestrator update); proposed for the
  ocean (0015) and map-ui (0016, 0017) streams. 0014 is accepted because the
  `conditions_snapshot` table and its routes are already in `schema.sql` / `docs/api.md`;
  the implementation is still in the ocean stream (said in the ADR).
- 0003 elaborates ADR 0002's one-line mention of `init_app`; it does not supersede it.
  0001/0002 needed no correction.
- No separate ADR for the parallel-agent protocol: `~/code/CLAUDE.md` is not readable
  from this workspace, and the repo-visible part (one owner per route, integrator-only
  shared files) is covered in 0003.
- Literal values cited by constant (`NEARBY_RULE_M`, `TRIP_WINDOW_DAYS`, `MERGE_DISTANCE_M`,
  `DEFAULT_TTL_S`, `AIS_MAX_AREA_DEG2`, `MAPLIBRE_VERSION`, `BASE_URL`, `USER_AGENT`, ...),
  stated only where recorded as evidence (Nominatim policy limits, aisstream limits,
  fixture sizes, live-verification results).

## Assumptions
- "Planning conversation 2026-11-29" claims (map-first, oceanographer base map,
  Google-Maps-easy placement, logbook sheet + journal) come from the assignment's product
  context.
- Ocean dates written as 2026-11-30 in that stream's fixtures are UTC (commit times on
  main are 2026-11-29 ~20:40 -0500).

## Known limitations
- The ocean stream's `conditions.py` is not written yet; 0015 is based on its layer
  catalogue, CRW/moon modules and recorded fixtures. map-ui notes contain only a
  preflight; 0016/0017 are based on its code.
- Nothing here was verified live except the Nominatim usage policy page and the MapLibre
  v5-to-v6 migration guide (both fetched 2026-11-29 and cited).

## Unresolved issues (factual conflicts found; not resolved here)
1. Nominatim policy vs map-ui: the picker calls `/api/geocode` on `input` (debounced
   300 ms, from 2 characters; `runSearch` in map-ui `static/js/map/inbox.js`). The policy
   forbids client-side auto-complete search. Server throttle/cache keep the rate legal.
   Proposed: geocode only on Enter or a button; keep local site/POI matches live. (0008)
2. MapLibre/basemap duplicated: logbook `MAPLIBRE_VERSION` (v4, UMD script, no SRI,
   `server.arcgisonline.com`, maxzoom 12) vs map-ui (v6 ES module with SRI,
   `services.arcgisonline.com`, maxzoom 13). Orchestrator to unify on thermocline.web. (0016)
3. `docs/api.md` says every JSON field uses SI names, but `GET /api/ais/vessels` returns
   `sog_kn` (knots) under the same contract. Recorded as a deliberate exception in 0004;
   the sentence in api.md could say so.
4. `.claude/agent-notes/api.md` lists routing-level HTML 404/405 under `/api/` as a
   known limitation; fixed on main by `e4fbb34` (0009). Notes are historical, not wrong.
5. Shearwater fixture is named `two_dives.db` but holds three real computer logs (two
   imported, one in `DeletedLogs`) plus one synthetic corrupt log; real serial and dive
   dates are kept, free text replaced. The assignment's "two dives" summary undercounts. (0011)
6. Network gate: `api/geocode.py` reads `NETWORK_ENABLED` with default true, POI/AIS with
   a falsy default; `POST /api/pois/fetch` checks the gate before validating input, while
   geocode/reverse and AIS `watch` validate first. Harmless today. (0010)
7. `dive.trip_id` has two writers: `PATCH /api/dives/<id>` (api) and the trips API
   (logbook). Contract should name the normal path. (0020)
8. `POST /api/dives/<id>/conditions` does not say whether a second POST replaces a
   stored snapshot. (0014)
9. Snapshot currents (ERDDAP `nesdisSSH1day`, geostrophic) and the currents map layer
   (Copernicus model) are different products. Not a bug; noted in 0015.

## Recommended follow-up
- At ocean / map-ui merge: flip 0015-0017 to accepted (or revise), and supersede rather
  than edit if a decision changed.
- Resolve conflicts 1, 2, 3 and 7 in `docs/api.md` / code.

## Final stream state
COMPLETED
