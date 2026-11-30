# 0027: The GEBCO basemap hands off to NOAA charts zoomed in; no free reef-scale depths exist outside US waters

Status: accepted, 2026-11-30

## Decision

- The "GEBCO" basemap shows the GEBCO grid up to `GEBCO_HANDOFF_ZOOM` (11). From there it
  shows NOAA electronic navigational charts (ENC) as rendered by NOAA's Maritime Chart
  Service, one export per tile (`chartTiles`, `NOAA_CHART` in
  `src/thermocline/static/js/map/basemaps.js`), on top of the Ocean basemap and World Topo
  (ADR 0026). Where NOAA has no chart the export is transparent, so outside US waters the
  Ocean map shows, and inland the topo.
- Chart soundings follow the units setting: `DisplayDepthUnits` 2 (feet) for imperial, the
  app default, and 1 (metres) for metric. `createMap` passes the units to `baseStyle`.
- The "Ocean" basemap is unchanged. Basemaps are now one table of layers, each with its
  zoom range and the basemaps it belongs to (`basemapLayers`); visibility is derived from it.

## Alternatives

- NOAA raster chart tiles (`tileservice.charts.noaa.gov`): the host no longer answers; NOAA
  retired its raster charts.
- GEBCO at every zoom: a ~450 m grid (15 arc-seconds), blocks of 13–26 px at z12–13, no
  coastline or labels.
- NCEI seafloor relief (DEM global mosaic hillshade): reef structure at Molasses Reef, but
  ~0.45 s per tile and GEBCO-coarse outside US coastal models; a candidate overlay later.

## International sources (checked 2026-11-30 over Bonaire, Grand Cayman, Cozumel, La Parguera PR, St. Croix)

| Source | Result |
|---|---|
| NOAA ENC (this ADR) | Full detail in Puerto Rico and the USVI; transparent at Bonaire; a little coarse detail at Cayman and Cozumel |
| Esri World Ocean Base | z12–13 tiles in PR and USVI only; 404 at Bonaire, Cayman, Cozumel (the topo fill of ADR 0026 shows there) |
| NCEI DEM global mosaic hillshade | Detailed in PR/USVI; GEBCO-blocky at Bonaire |
| GMRT (Columbia, merged multibeam) | Works (CORS `*`, ~1.3 s/tile); no finer than GEBCO in the shallows at Bonaire |
| EMODnet bathymetry | Capabilities returned no usable layers |
| OpenSeaMap sea marks | Tiles answer, nearly empty at these spots |
| Allen Coral Atlas | 5 m reef geomorphic and benthic zones for tropical reefs, vector tiles with CORS `*`: the Caribbean supplement (ADR 0028) |

No free source has reef-scale depths in non-US Caribbean waters; reef outlines and zones at
5 m (Allen Coral Atlas) and satellite imagery are the best detail available there.

## Evidence

- Chart export over Molasses Reef at z14: soundings, the reef light ("Fl R 6s 42ft 5M"),
  mooring buoys; ~0.1 s per tile at z14, ~0.7 s at z11; `DisplayDepthUnits=1` renders the
  same tile in metres ("13m" light height). The service's default is 2 (feet).
- Headless Chrome on the GEBCO basemap: Keys z9 requests only GEBCO; Keys z12 and La
  Parguera z13 show the chart; Bonaire z13 shows the Ocean/topo fallback; the crater z13
  shows topo.
- Tests: `tests/js/map-ui/basemaps.test.mjs` (hand-off zooms and layer order, chart URL,
  units, Ocean untouched, button title).

## Consequences

- NOAA's chart terms: not for navigation; attribution "NOAA Office of Coast Survey ENC".
  For a hosted app (ADR 0025), check the service's usage expectations.
- Chart tiles are rendered per request (no tile cache on NOAA's side for arbitrary
  boxes), so a busy zoomed-in view makes tens of export requests.
