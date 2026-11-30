# 0028: Reef zones from the Allen Coral Atlas, as vector tiles coloured in the browser

Status: accepted, 2026-11-30

## Decision

- A "Reef zones" overlay shows the Allen Coral Atlas geomorphic classes (reef crest, reef
  flats, slopes, patch reefs, lagoons; 5 m, tropical reefs worldwide) from zoom 12
  (`REEF_MINZOOM`). It is the supplement for the Caribbean and other non-US waters, where
  no free reef-scale depths exist (ADR 0027).
- Data comes as Mapbox vector tiles from the atlas's public GeoServer (WMS `GetMap`,
  `format=application/vnd.mapbox-vector-tile`, MapLibre's `{bbox-epsg-3857}` placeholder),
  coloured by `class_name` in the browser (`reefSource`, `reefLayers`, `REEF_CLASSES` in
  `src/thermocline/static/js/map/reefs.js`). Fill only: an outline layer also traced the
  edges where each tile clips a polygon, a grid of seams.
- Home map: a "Reefs" group with a toggle (remembered) and a legend. Inbox picker: always
  on, since reef outlines help place a pin. Layer order lives in `layerorder.js`: ocean
  rasters, then reef zones, then POIs and sites (`rasterAnchor`).

## Alternatives

- The atlas's WMS images: grey only. Its single style is a plain polygon style, and a
  styled request (`SLD_BODY`) is refused with 403.
- GeoJSON over WFS per view: works with CORS `*`, but 325 KB (Bonaire) to 3.4 MB (Keys)
  for a z12 view, against 7–250 KB per vector tile.
- Bathymetry for the Caribbean (GMRT, NCEI global mosaic, EMODnet): no finer than GEBCO in
  the shallows (ADR 0027).
- Benthic classes (coral/algae, seagrass, sand, rubble, rock) from the same atlas: also
  served; a possible second layer later.

## Evidence

- Probed 2026-11-30: vector tiles with CORS `*` — Bonaire z13 6.8 KB in 0.12 s, Keys z14
  27 KB in 0.18 s, Keys z12 248 KB in 1.3 s; `class_name` values around Salt Pier, Bonaire:
  Sheltered Reef Slope, Outer Reef Flat, Shallow Lagoon, Reef Crest, Inner Reef Flat.
- Headless Chrome against a copy of the database: Bonaire's west-coast fringing reef and
  Lac Bay flats at z13; Molasses and French Reef zones in the Keys; the inbox picker after
  a "Kralendijk" search shows Bonaire's and Klein Bonaire's reefs; layer order SST, reef
  zones, POIs, sites.
- Tests: `tests/js/map-ui/reefs.test.mjs`; the home page mount in `tests/test_web_pages.py`.

## Consequences

- Attribution: "Reef zones: Allen Coral Atlas (CC BY 4.0)". The atlas server is a public
  research service; for a hosted app (ADR 0025), check its usage expectations or cache.
- Vector tiles load in MapLibre's worker, so a slow atlas server only delays the overlay.
