# RESUME

Live status for thermocline. Update as work lands.

## Status (2026-11-30)

All eight streams are merged into `main` and integrated; the full suite is green
(pytest, `node tests/js/map-ui/index.js`, `node --test 'tests/js/logbook/*.test.js'`,
ruff). Frank's Shearwater export imports end to end: 78 dives, a re-import adds 0, and
all 78 start in the site inbox (the export has no location text). ADRs 0001–0020 are
accepted (index: `docs/adr/README.md`).

## Streams (all COMPLETED and merged; branches kept until Frank has run it on the Mac)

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

Per-stream design notes, assumptions and limitations: `.claude/agent-notes/<stream>.md`.

## Integration decisions (2026-11-30)

- Logbook mini map now uses `thermocline.web`'s MapLibre pin and basemap (ADR 0016).
- Inbox search: typing searches your sites and the local POI table; place search
  (Nominatim) runs only on Enter (ADR 0008, usage policy).
- `docs/api.md`: deep link `/?site=&lat=&lon=`; conditions POST replaces the snapshot;
  `sog_kn` is the one non-SI field.

## Not verified live (blocked from the build workspace; check on the Mac)

Nominatim; Overpass; Wikidata SPARQL; aisstream websocket; Copernicus WMTS currents tiles;
WaveWatch III (PacIOOS); Esri basemap tiles; GEBCO WMS (and its CORS); unpkg CDN.
Verified live from the workspace: NOAA ENC Direct (wrecks), NASA GIBS layers, NOAA ERDDAP
(MUR SST, chlorophyll, Kd490, altimetry currents, Coral Reef Watch DHW/BAA/HotSpot).
Exact URLs per source: the `pois`, `ocean`, `ais`, `api` and `map-ui` agent notes.

## Follow-ups (not started)

- Chlorophyll legend is log-scaled in the colour ramp but the contract has no
  `legend.scale`; Copernicus layers have no legend (`legend_url` proposal in ocean notes).
- Currents come from altimetry: null for roughly the last two months and before 2017-02.
- `dive.trip_id` has two writers (`PATCH /api/dives/<id>` and the trips API); fine today.
- `NETWORK_ENABLED` defaults differ per package when the key is missing (always set by
  `create_app`, so no effect).
- Subsurface XML one-time migration (MacDive history) was planned but not built.
- Photos table exists; no UI yet.

## Next

1. Frank on the Mac (README): `brew install autoconf automake libtool pkg-config`,
   `scripts/build-libdc.sh`, `uv sync`, import the export, run, open the map.
2. Check the not-verified-live list in a real browser; fix what breaks.
3. Place sites from `/inbox`; then `flask capture-conditions --missing` and
   `flask fetch-pois --bbox w,s,e,n` for the areas you dive.
4. Optional: `.env` with `AISSTREAM_API_KEY` for live ships.
