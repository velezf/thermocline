# 0026: Esri World Topo fills inland gaps in the ocean basemap; missing ocean tiles load as transparent

Status: accepted, 2026-11-30

## Decision

- The ocean basemap (ADR 0017) asks Esri for real 404s on missing tiles
  (`?blankTile=false` on World Ocean Base and Reference) instead of its grey "Map data not
  yet available" image.
- Ocean tiles are fetched through a MapLibre custom protocol (`GAP_PROTOCOL`,
  `loadGapTile` in `src/thermocline/static/js/map/basemaps.js`): a real tile passes
  through; a 404 or a failed fetch becomes a 1x1 transparent PNG that counts as loaded.
  The cut-over is in JavaScript only (`gapTiles`), so the URL constants in
  `thermocline.web` stay plain `https` URLs.
- Esri World Topo (`OCEAN_LAND`, `ESRI_WORLD_TOPO_TILES`) sits under the ocean layer from
  z11 (`LAND_FALLBACK_MINZOOM`) and shows wherever ocean tiles are missing. The home map,
  the inbox picker and the logbook sheet's mini map all use it.

## Alternatives

- `blankTile=false` alone: Esri's 404 carries no CORS headers, so the browser reports a
  failed tile and MapLibre keeps stretching the coarser parent tile over the gap. Reached
  by the picker's animated search, the crater showed a blurry ocean tile; loaded straight
  at z13, a blank map.
- Cap the ocean source at z10: loses the US coastal detail (to z13) that shows reefs.
- Satellite as the fill: a patchwork next to the pale ocean style; the Satellite basemap
  button stays for spotting things from above.
- Detect the placeholder image by size or hash: depends on Esri's current placeholder file.

## Evidence

- 2026-11-30, Homestead Crater (Midway, Utah; 40.5239, -111.4850): World Ocean Base and
  Reference return HTTP 200 with the same placeholder image at z11–z13 (14,226 bytes,
  identical checksum; Photoshop slice `missing_ocean96`), and 404 with `blankTile=false`.
  World Topo has real tiles there to z16 and beyond, with `Access-Control-Allow-Origin: *`.
- Headless Chrome on the fix: the picker's search for "Homestead Crater" lands on topo
  detail; the mini map zoomed in shows topo; the Florida Keys at z12 still show the ocean
  basemap and its reef labels.
- Tests: `tests/js/map-ui/basemaps.test.mjs` (blankTile, land layer order and zoom, gap
  protocol: pass-through, 404, failed fetch, cancel, single registration);
  `tests/test_web_pages.py` and `tests/test_logbook_pages.py` (constants, mini map).

## Consequences

- From z11 the map also requests topo tiles under ocean tiles that exist (more requests
  to Esri on coasts); acceptable for a one-person app (ADR 0017 terms; see ADR 0025 for a
  hosted app).
- An offline or failed ocean tile now shows topo (or nothing, if topo also fails) rather
  than an error.
