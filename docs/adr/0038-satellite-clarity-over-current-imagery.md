# 0038: Satellite lays Esri's Clarity imagery over current imagery; missing tiles are 404s

Status: accepted, 2026-12-01

## Decision

- The Satellite basemap asks Esri World Imagery for `?blankTile=false` (`BASEMAPS.satellite` in
  `src/thermocline/static/js/map/basemaps.js`, mirrored as `ESRI_WORLD_IMAGERY_TILES` in
  `thermocline.web`). Where Esri has no imagery at a zoom it answers 404, not a grey "Map data
  not yet available" tile, and MapLibre keeps the last real tile stretched. This is how the
  Ocean map already treats its gaps (ADR 0026).
- From zoom 11 a second layer, `base-satellite-clarity`, lies over it: Esri's Clarity release of
  World Imagery (`SATELLITE_CLARITY`, mirrored as `ESRI_WORLD_IMAGERY_CLARITY_TILES`). Clarity is
  fetched through the gap protocol, so where it has no tile the current imagery underneath shows.
  Its source stops at z18 and is stretched past it.

## Alternatives

- `blankTile=false` alone: it fixes the grey tiles in Bonaire, but the Key Largo reef tract stays
  flat water when zoomed in.
- Clarity alone: in Bonaire it has nothing past z17 (and redirects to Esri Wayback before that),
  where current imagery reaches z18.
- Current imagery over Clarity: current imagery answers 200 with flat water over Key Largo, so it
  would cover Clarity's reefs.
- A lower `maxzoom` on current imagery: land sites (Blue Grotto, Homestead Crater, Lake Allure)
  have real z19 tiles, which it would throw away.

## Evidence

- Frank, 2026-12-01: "we lost the zoomed in satilite data somehoe".
- Tiles fetched 2026-12-01 at Frank's sites (byte sizes):
  - Molasses Reef, current imagery: blurry from z12 and a flat ~700-byte water tile from z17.
  - Molasses Reef, Clarity: the reef tract at z12–z18.
  - Buddy Dive House Reef, current imagery: real to z18; z19 is the 2.5 KB grey placeholder, a
    404 with `blankTile=false`.
  - Blue Grotto, Homestead Crater and Lake Allure: real z19 tiles from both services.
- Headless Chrome on a copy of Frank's log, Satellite with the overlays off:
  - Bonaire at map zoom 18.6: grey "Map data not yet available" across the screen on `main`;
    real imagery on this branch.
  - Molasses Reef at map zoom 12: a blur on `main`; the reef tract on this branch.
  - Past map zoom ~16 offshore, Clarity is pixelated too: Esri has no finer imagery there.
- Tests: `tests/js/map-ui/basemaps.test.mjs` (the satellite URL asks for 404s; the Clarity
  layer sits just above it from zoom 11, through the gap protocol, satellite only);
  `tests/test_web_pages.py` (the Python constants match the JS).
