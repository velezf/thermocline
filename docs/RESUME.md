# RESUME

Live status for thermocline. Update as work lands.

## Status (2026-11-29 20:55 ET)

`main` has the base skeleton plus five merged streams; full suite green (422 pytest,
35 node tests, ruff clean). Frank's Shearwater export imports end to end: 78 dives,
re-import adds 0, all 78 in the site inbox (no location text in the export).
Three streams were still in progress when this was written; their branches hold their
committed work (see Streams). Unmerged branches are NOT reviewed.

## Streams

| Stream | Branch | Package | State |
|---|---|---|---|
| Dives/sites/settings API | `feat/api` | `thermocline.api` | COMPLETED, merged `09fde92` |
| Live ships relay | `feat/ais` | `thermocline.ais` | COMPLETED, merged |
| Shearwater import | `feat/shearwater-import` | `thermocline.importers`, `thermocline.libdc` | COMPLETED, merged |
| Points of interest | `feat/pois` | `thermocline.pois` | COMPLETED, merged |
| Logbook, journal, trips | `feat/logbook` | `thermocline.logbook` | COMPLETED, merged |
| Map + site picker | `feat/map-ui` | `thermocline.web` | IN PROGRESS (branch has partial commits) |
| Ocean layers + conditions | `feat/ocean` | `thermocline.ocean` | IN PROGRESS (branch has partial commits) |
| ADRs 0003+ | `docs/adrs` | `docs/adr/` | IN PROGRESS |

Per-stream design notes: `.claude/agent-notes/<stream>.md` on each branch.

## Open items for integration

- Unify the MapLibre pin and basemap tile URL: logbook (`thermocline/logbook/pages.py`)
  and map-ui (`thermocline/web/__init__.py`) each pin their own; point logbook at web's
  constants when map-ui merges.
- Add the `/?site=<id>&lat=&lon=` deep link (used by logbook sheets) to `docs/api.md`
  Pages once map-ui implements it.
- Flip "proposed" ADRs to accepted as map-ui and ocean merge.

## Not verified live (blocked from the build workspace; check on the Mac)

Nominatim; Overpass; Wikidata SPARQL; aisstream websocket; Copernicus WMTS; Esri
basemap tiles; unpkg CDN. Verified live: NOAA ENC Direct (POIs), NASA GIBS and NOAA
ERDDAP (ocean stream, in progress).

## Next

1. Finish and merge map-ui, ocean, adrs (serially, full suite after each).
2. Frank on the Mac: `brew install autoconf automake libtool pkg-config`,
   `scripts/build-libdc.sh`, `uv sync`, import the export, run (README).
3. Place sites from `/inbox`; `flask capture-conditions --missing`; `flask fetch-pois`.
