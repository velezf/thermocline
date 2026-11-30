# Agent notes: ocean

## Preflight report

- Stream: ocean
- Branch: feat/ocean
- Worktree: /home/claude/thermocline/.claude/worktrees/ocean
- Base commit: b4905473d2f0c935f08b1a9642277e0cb4430890 (checked: HEAD matched the base, tree clean)
- Objective: map layer catalogue (`GET /api/layers`) and per-dive ocean conditions
  snapshots (`GET /api/conditions`, `POST/GET /api/dives/<id>/conditions`,
  `flask capture-conditions --missing`) per docs/api.md "Ocean layers and conditions".
- May modify: src/thermocline/ocean/, tests/test_ocean_*.py, tests/fixtures/ocean/,
  .claude/agent-notes/ocean.md. Writes only to the table conditions_snapshot; reads dive/site.
- Validation: `uv run pytest -q`, `uv run ruff check .`

## Stream / branch / worktree / base

ocean · feat/ocean · /home/claude/thermocline/.claude/worktrees/ocean · b4905473

## Final commit(s)

ec266b5 → ff820f1 (13 commits, TDD pairs), plus this notes commit. Test commits show RED
for the intended reason: stubs existed, so failures were NotImplementedError, 404 or
assertion errors. They were never import errors.

## Objective

See the preflight report. Status: done.

## Files changed

- `src/thermocline/ocean/__init__.py`: `init_app` registers the blueprint and the `capture-conditions` command
- `src/thermocline/ocean/layers.py`: `LAYERS` (data) and the pure `build_layers(date, today=)` and `tile_url`
- `src/thermocline/ocean/erddap.py`: `GridSource`, `build_url`, `point_value` (nearest day, then nearest cell; axis retry), `NoData`/`FetchError`
- `src/thermocline/ocean/conditions.py`: dataset lists per value, `compute_conditions`, `current_from_uv`, `PoliteSession`
- `src/thermocline/ocean/moon.py`: Meeus low-precision phase and illumination
- `src/thermocline/ocean/bleaching.py`: `dhw_to_alert` and `baa_to_alert`, ported from el-nino-watch-2026.qmd (the docstring credits it)
- `src/thermocline/ocean/store.py`: snapshot read and write (INSERT OR REPLACE), HTTP session injection, capture glue
- `src/thermocline/ocean/routes.py`, `src/thermocline/ocean/cli.py`
- `tests/test_ocean_layers.py`, `test_ocean_astro_bleaching.py`, `test_ocean_erddap.py`, `test_ocean_conditions.py`
- `tests/fixtures/ocean/*`: ERDDAP responses, with `recorded.json` indexing URL, status and record date

## Tests and checks run

- `uv run pytest -q` → 94 passed (88 ocean + 6 base), exit 0
- `uv run ruff check .` → All checks passed
- Live manual checks from this workspace on 2026-11-30, not part of the suite:
  - `point_value` against live MUR and CRW DHW, including the retry up to `last`
  - `compute_conditions` with a real `requests.Session` for (25.0, -80.3) 2025-06-15, (-16.5, 145.8) 2026-11-27 and (25.0, -80.3) 2012-08-01. Every value except waves came back.
  - Every GIBS tile URL `build_layers` makes, for the default dates and for each layer's start date → HTTP 200 PNG

## Design decisions

- **Layers.** Each layer gets its own date: the requested day, clamped to `today - latency_days`. Latency is 2 days for MUR SST and anomaly and 1 day for chlorophyll and currents. A layer with no data that early (date before its `start`) is left out, not clamped forward. GIBS layers use EPSG:3857 `GoogleMapsCompatible_Level7`, so maxzoom is 7 and MapLibre overzooms past it (zoom 8 returns HTTP 400 live). Copernicus layers use an XYZ template on the KVP GetTile, `TIME=<date>T12:00:00Z`, the surface `ELEVATION`, and maxzoom 8.
- **What GIBS does not carry.** There is no Kd490 or water-clarity layer and no Coral Reef Watch layer on GIBS (I searched the live capabilities document). I added `chlorophyll_viirs` (NOAA-20) next to MODIS Aqua, because MODIS Aqua is near end of mission.
- **Legends** come from the GIBS v1.3 colour maps (9 sampled stops; min/max are the finite ends). Chlorophyll is log-scaled, but the contract legend has no `scale` key; see Unresolved issues. The Copernicus legends are `null` because the default style range is not documented.
- **ERDDAP point queries.** One request per dataset fetches a box of ±`cells` grid cells over ±`days` days. The pick order is: nearest day, then nearest cell (cos-lat scaled), then nearest to 12:00 UTC. This covers cloud, land-masked coast pixels and publication lag in one request. When the time window runs past a dataset end, ERDDAP returns a 404 naming the axis limit, and the query is retried with `last` or index `0`. coastwatch.noaa.gov hides ERDDAP's message behind an HTML 404 page. For those, one blind retry to `last` happens only within 60 days of today, so an old date can never pull years of data. Brackets are percent-encoded.
- **Each value has an ordered list of datasets**, and the first that answers wins (see `conditions.py`):
  - SST: jplMURSST41, then CoralTemp noaacrwsstDaily (1985+)
  - Chlorophyll: DINEOF gap-filled 9 km, then NOAA-20 NRT, then MODIS NRT and science-quality daily, then 8-day composites
  - Kd490: the same pattern
- **Coral bleaching.** The alert is `baa_to_alert(BAA 7-day max, DHW, HotSpot)`; with no BAA it falls back to DHW and HotSpot. It is null only when BAA and DHW are both missing.
- **Currents** use absolute geostrophic velocity from altimetry (nesdisSSH1day, 2017-02 onward, about 2 months behind). It is the only global, current surface-velocity dataset on these ERDDAPs: jplOscar ended in 2014 and the HYCOM sets end in 2018. A note in `sources` says it has no wind-driven or tidal part. `current_dir_deg` is the direction the water flows toward, `atan2(u, v)`.
- **Moon.** It uses the dive's `start_local`, treated as UTC because there is no time zone; the phase error is under 0.02. `/api/conditions` uses 12:00 UTC on the date. It is tested against eclipse-timed new and full moons (matches to better than 0.001).
- **`sources`.** Each value records `{dataset, date_used, url, lat, lon}` (lat/lon is the grid cell used). A failed value has `{dataset: null, date_used: null, url, reason, tried:[...]}`. The bleaching entry also has `inputs` and `input_sources`.
- **Politeness.** Requests run in sequence, with `OCEAN_REQUEST_DELAY_S` (default 0.25 s) between ERDDAP requests and `OCEAN_CAPTURE_DELAY_S` (default 1 s) between dives in the CLI. The User-Agent is `thermocline/0.1 (private dive log; ocean conditions)`, with no personal details.
- **Injection and routes.** The HTTP session is injected with `app.config["OCEAN_HTTP_SESSION"]`. The 503 check comes after input validation and the 404/409 checks. POST replaces any existing snapshot; the CLI only fills dives that have no snapshot.

## Assumptions

- `--missing` is the CLI's only mode: the contract describes the command as "dives that have a site but none yet", so the flag is accepted but changes nothing.
- `GET /api/conditions` without `date` uses yesterday (UTC).
- `Conditions` from the live route has `dive_id: null` and `captured_at` set to now.

## Known limitations

- Waves: `NWW3_Global_Best` on pfeg redirects (302) to `pae-paha.pacioos.hawaii.edu`, which this workspace cannot reach. As a result `wave_height_m` was null in every live check here, and `waves.json` is a handwritten fixture.
- Currents are null for the most recent ~2 months (altimetry lag) and before 2017-02-13.
- S-NPP VIIRS ended on 2026-11-02, so the S-NPP-only products are not used. The gap-filled products run about 2–3 months behind; recent dives fall through to NRT and MODIS.
- Near the antimeridian or the poles, the search box is clamped to the grid edge, not wrapped.

## External calls NOT verified live (please check on the Mac)

1. **Copernicus Marine WMTS (not reachable here; built from the docs and the STAC record):**
   `https://wmts.marine.copernicus.eu/teroWmts?SERVICE=WMTS&VERSION=1.0.0&REQUEST=GetTile&LAYER=GLOBAL_ANALYSISFORECAST_PHY_001_024/cmems_mod_glo_phy-cur_anfc_0.083deg_PT6H-i_202406/sea_water_velocity&FORMAT=image/png&TILEMATRIXSET=EPSG:3857&TILEMATRIX=3&TILEROW=3&TILECOL=2&TIME=2026-11-28T12:00:00Z&ELEVATION=-0.49402499198913574&STYLE=cmap:speed`
   Check three things:
   - whether `STYLE=cmap:speed` and `STYLE=vectorStyle:vector` render
   - whether `TIME` without nanoseconds is accepted
   - whether `ELEVATION` is accepted (or drop it)

   The STAC record showed the dataset version `_202406` as current on 2026-11-29.
2. **WaveWatch III:** `https://coastwatch.pfeg.noaa.gov/erddap/griddap/NWW3_Global_Best.json?Thgt[(2025-06-15T00:00:00Z):1:(2025-06-15T23:59:59Z)][(0.0)][(24.5):1:(25.5)][(279.2):1:(280.2)]` (it redirects to PacIOOS `ww3_global`). The variable names come from the live pfeg info page; the data itself was never fetched.
3. **Never queried for data, only their live info pages were read:**
   - nesdisVHNnoaa20chlaDaily
   - erdMH1chla8day_R2022NRT
   - erdMH1chla8day
   - erdMH1chla1day
   - erdMH1kd4901day_R2022NRT
   - erdMH1kd4908day_R2022NRT
   - erdMH1kd4908day
   - erdMH1kd4901day
   - noaacrwsstDaily

   Of these, erdMH1chla1day, erdMH1kd4901day_R2022NRT and erdMH1kd4901day did answer during the live `compute_conditions` checks.

**Verified live (HTTP 200, real responses recorded as fixtures on 2026-11-30):**
- jplMURSST41
- nesdisVHNnoaaSNPPnoaa20chlaGapfilledDaily
- erdMH1chla1day_R2022NRT
- nesdisNPPN20S3AkdSCIDINEOFDaily
- nesdisSSH1day
- noaacrwdhwDaily, noaacrwbaa7dDaily, noaacrwhotspotDaily (coastwatch.noaa.gov)
- the ERDDAP axis-limit error messages and coastwatch.noaa.gov's HTML 404 page
- all four GIBS layers and their dates

## Unresolved issues

- Proposed contract addition (I did not make it): add an optional `scale: "linear"|"log"` to `Layer.legend` in docs/api.md, so the browser can draw the chlorophyll legend correctly. Today the scale is only stated in a comment in `layers.py`.
- Proposed contract addition: an optional `legend_url` for layers whose legend the service provides (Copernicus `REQUEST=GetLegend&FORMAT=application/json`), in place of `legend: null`.

## Recommended follow-up

- Run the unverified URLs above on the Mac. Once Copernicus is reachable, fill in the currents legend.
- For recent dives, consider a second currents source, for example Copernicus point extraction or an ERDDAP that serves RTOFS/HYCOM, if one turns up.
- Logbook stream: show `sources[field].reason` next to null values, and `date_used` when it differs from the dive date.

## Final stream state

COMPLETED
