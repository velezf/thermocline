# RESUME

Live status for thermocline. Update as work lands.

## Status (2026-11-30)

Public at https://github.com/velezf/thermocline (MIT, `LICENSE`); `main` tracks `origin`.
All streams below are merged into `main`; the suite is green (pytest, `node
tests/js/map-ui/index.js`, `node --test 'tests/js/logbook/*.test.js'`, `ruff check`).
On Frank's Mac libdivecomputer is built at `LIBDC_COMMIT` and the libdc-marked tests run
(no skips). Frank's Shearwater export imports end to end: 78 dives, a re-import adds 0,
all 78 start in the site inbox (the export has no location text). ADRs 0001–0021 are
accepted (index: `docs/adr/README.md`).

## Streams (all COMPLETED and merged; branches kept locally until Frank says to delete)

| Stream | Branch | Package |
|---|---|---|
| Dives/sites/settings API | `feat/api` | `thermocline.api` |
| Live ships relay | `feat/ais` | `thermocline.ais` |
| Shearwater import | `feat/shearwater-import` | `thermocline.importers`, `thermocline.libdc` |
| Points of interest | `feat/pois` | `thermocline.pois` |
| Logbook, journal, trips | `feat/logbook` | `thermocline.logbook` |
| Ocean layers + conditions | `feat/ocean` | `thermocline.ocean` |
| Map + site picker | `feat/map-ui` | `thermocline.web` |
| ADRs 0003–0020 | `docs/adrs` | `docs/adr/` |
| Sheet sources as a short list | `fix/logbook-conditions-sources` | `thermocline.logbook` |
| Change site from the sheet | `feat/change-dive-site` | `thermocline.logbook`, `.web`, `.api` |

Per-stream design notes, assumptions and limitations: `.claude/agent-notes/<stream>.md`.

## Integration decisions (2026-11-30)

- Logbook mini map now uses `thermocline.web`'s MapLibre pin and basemap (ADR 0016).
- Inbox search: typing searches your sites and the local POI table; place search
  (Nominatim) runs only on Enter (ADR 0008, usage policy).
- `docs/api.md`: deep link `/?site=&lat=&lon=`; conditions POST replaces the snapshot;
  `sog_kn` is the one non-SI field.
- The sheet's conditions sources are a collapsed list (label, linked dataset, nearest-day
  flag); the full provenance stays in `sources_json` and the API.
- Moving a dive to another site drops its conditions snapshot (ADR 0021); the picker
  opens on one dive at `/inbox?dive=<id>` (`docs/api.md`, Pages).

## Verified live (2026-11-30, from the Mac)

unpkg MapLibre pin (both SRI hashes match); Esri ocean, reference and imagery tiles; GEBCO
WMS; NASA GIBS; Copernicus WMTS currents (speed and arrows); all with CORS and rendered in
Chrome with no failed requests. Nominatim search and reverse; NOAA ENC Direct; Wikidata
SPARQL; NOAA ERDDAP point values including WaveWatch III (about 20 s per conditions
lookup, nine serial queries). NOT verified: Overpass (public instance answered "at
capacity" twice) and the aisstream websocket (no key yet). Exact URLs per source: the
`pois`, `ocean`, `ais`, `api` and `map-ui` agent notes.

## Follow-ups (not started)

- `scripts/build-libdc.sh` exits 1 after a successful build: its final
  `ls libdivecomputer.{dylib,so}` always misses one name under `pipefail`
  (`~/code/papercuts.md`, 2026-11-30). The README's `build-libdc.sh && uv sync` stops there.
- Export (UDDF / Subsurface XML), backups and manual dive entry were promised at planning
  and are not built; the log lives only in `instance/`.
- No UI to rename, move or delete a site (`PATCH`/`DELETE /api/sites/<id>` exist); a
  site left with no dives after a move stays on the map and in search.
- `GET /api/conditions` is not used by the map (no "conditions now" card); the time bar
  stops at the latest day although Copernicus publishes a forecast.
- Overpass: one hard-coded endpoint, no retry or mirror.
- `ruff format --check` would reformat 41 files; "ruff" in the suite means `ruff check`.
- ADRs 0014–0018 are accepted but still describe states that later work resolved.
- Chlorophyll legend is log-scaled in the colour ramp but the contract has no
  `legend.scale`; Copernicus layers have no legend (`legend_url` proposal in ocean notes).
- Currents come from altimetry: null for roughly the last two months and before 2017-02.
- `dive.trip_id` has two writers (`PATCH /api/dives/<id>` and the trips API); fine today.
- `NETWORK_ENABLED` defaults differ per package when the key is missing (always set by
  `create_app`, so no effect).
- Subsurface XML migration: the 2026 `.ssrf` export holds only Peregrine-era dives
  (63, one site with GPS), so it would bring trips and site names, not older history.
- Photos table exists; no UI yet.

## Next

1. Fix the `build-libdc.sh` final check.
2. Frank decides the order: export and backup, site editing, or the forecast side.
3. Place sites from `/inbox`; then `flask capture-conditions --missing` and
   `flask fetch-pois --bbox w,s,e,n` for the areas you dive.
4. Optional: `.env` with `AISSTREAM_API_KEY` for live ships.
