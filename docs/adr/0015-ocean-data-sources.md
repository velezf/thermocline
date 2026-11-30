# 0015: Ocean layers from GIBS and Copernicus tiles; point values from ERDDAP; CRW alerts ported from el-nino-watch-2026

Status: accepted, 2026-11-30

Ocean stream merged 2026-11-30 (`feat/ocean`).

## Decision

- **Map layers** (`GET /api/layers`): the server only describes layers and builds tile
  URL templates for a date (`LAYERS`, `build_layers` in `src/thermocline/ocean/layers.py`);
  the browser fetches the tiles itself, keyless (as ADR 0002 set out). Sea temperature,
  its anomaly and chlorophyll come from NASA GIBS WMTS; surface currents (speed and
  direction styles) from Copernicus Marine WMTS. A requested date is clamped to each
  layer's newest published day, and a layer with no data that early is left out.
- **Point values** for conditions (ADR 0014) come from server-side ERDDAP griddap
  queries on NOAA CoastWatch: MUR SST, gap-filled and NRT chlorophyll, gap-filled Kd490,
  geostrophic currents, and Coral Reef Watch DHW, HotSpot and 7-day bleaching alert area;
  wave height from WaveWatch III. Water clarity (Kd490) and bleaching are point values
  only, because GIBS has no layer for either.
- **Bleaching alert** labels use Frank's existing logic, ported to plain Python from
  `el-nino-watch-2026/el-nino-watch-2026.qmd` (`dhw_to_alert`, `baa_to_alert` in
  `src/thermocline/ocean/bleaching.py`): NOAA's 5-level scale, NOAA's BAA code preferred,
  a capped legacy code extended to Levels 3-5 from DHW.
- **Moon** phase and illumination are computed locally (Meeus), no network
  (`src/thermocline/ocean/moon.py`).

## Alternatives

- Tiles proxied through the server: more code and bandwidth for no benefit; these
  providers need no key.
- Sampling values from rendered tile colours: lossy and legend-dependent; ERDDAP returns
  numbers with units and the actual grid time.
- Copernicus Marine Toolbox / API for point values: needs an account and credentials.
- Rewriting the alert classification from NOAA's tables: Frank's version already
  handles the legacy 4-level BAA codes; porting keeps one behaviour across his projects.

## Evidence

- GIBS identifiers, zooms, start dates and colour maps were checked live against the
  GIBS capabilities document and colour maps; Copernicus WMTS was NOT fetched live
  (`layers.py` module docstring, ocean worktree).
- ERDDAP fixtures were recorded live from `coastwatch.pfeg.noaa.gov` and
  `coastwatch.noaa.gov`; the WaveWatch III dataset redirects to a host this workspace
  cannot reach, so its fixture is handwritten (`tests/fixtures/ocean/recorded.json`,
  commit `ec266b5`).
- The 5-level BAA definitions and the legacy 0..4 code range: `bleaching.py` docstring;
  tests in `tests/test_ocean_astro_bleaching.py` (ocean worktree).

## Consequences

- The currents layer (Copernicus model) and the snapshot's current (altimetry-derived
  geostrophic current) come from different products and can disagree.
- `conditions.py` (point queries, capture routes) is not written yet; this ADR records
  what the stream's fixtures and docstrings commit to.
