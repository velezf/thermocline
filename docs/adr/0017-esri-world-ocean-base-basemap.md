# 0017: Esri World Ocean Base is the default basemap; satellite and GEBCO are keyless alternatives in one style

Status: proposed, 2026-11-29

Map-ui stream in progress; finalise at merge.

## Decision

- The default basemap is Esri World Ocean Base with the World Ocean Reference labels on
  top: shaded bathymetry, so the "oceanographer base map" overlays (ADR 0015) sit on
  seafloor relief rather than a road map.
- Alternatives the user can switch to: Esri World Imagery (spotting reefs when dropping
  a pin) and the GEBCO grid (WMS `GetMap` in EPSG:3857 via MapLibre's
  `{bbox-epsg-3857}` placeholder). All three are keyless and fetched by the browser.
- Every basemap is a source in one MapLibre style, switched by layer visibility, so
  ocean, POI, site and ship overlays survive a basemap switch; the choice is remembered
  in `localStorage` and an unknown value falls back to the ocean basemap.
- URLs, zoom limits and attributions are declared once in `BASEMAPS` / `OCEAN_LABELS`
  (`src/thermocline/static/js/map/basemaps.js`, map-ui worktree); ADR 0016 makes that the
  single authority for every page.

## Alternatives

- OpenStreetMap / street styles: land-centric, no bathymetry.
- Commercial vector basemaps (Mapbox, MapTiler): need a key.
- `map.setStyle()` per basemap: drops every overlay added at runtime.
- GEBCO as the default: global and authoritative, but a lower maximum zoom than Esri's
  ocean tiles on US coasts (`maxzoom` values in `BASEMAPS`).

## Evidence

- `basemaps.js` header and `BASEMAPS` (sources, zoom notes "worldwide ~z10, US coasts
  ~z13", "Not for navigation (GEBCO and Esri ocean terms)"); tests in
  `tests/js/map-ui/basemaps.test.mjs` ("baseStyle holds every basemap, only the chosen
  one visible", "basemapVisibility falls back to ocean for an unknown key").
- `onReady` in `static/js/map/mapcore.js` documents that MapLibre's `load` event never
  fired in headless testing when a whole basemap source failed, hence a style-loaded
  fallback.
- Planning goal (2026-11-29): an "oceanographer base map" is the app's differentiator.
- Not recorded as verified live in the map-ui notes (still being written).

## Consequences

- Esri tiles carry "Powered by Esri" attribution and terms; this is a private,
  non-commercial app.
- The merged logbook mini map uses a different Esri host and zoom limit; see ADR 0016.
