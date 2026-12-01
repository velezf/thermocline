# 0046: Current particles stay on OpenStreetMap's water, and reach the model's coast

Status: accepted, 2026-12-01

## Decision

- **A water mask.** Particle layers declare `water_only`: `true` for current particles, `false`
  for wind, which blows over land too.
  - While a water-only layer is on, the map loads OpenStreetMap's `water` polygons from
    OpenFreeMap's keyless vector tiles (`https://tiles.openfreemap.org/planet`, zoom 0–14) as an
    invisible fill layer (`createWaterMask` in `static/js/map/watermask.js`).
  - When the map settles, the water in view is drawn into a hidden mask, with holes for islands.
  - A water-only particle that would be born or step onto land is reborn elsewhere.
  - Until the mask is ready, water-only particles are not drawn, so they never flash across land.
  - The layer and source are removed when no water-only layer is on. OpenFreeMap's credit
    (© OpenMapTiles, OpenStreetMap) joins the map's attribution while they are loaded.
- **Up to the model's coast.** Next to model land (cells without data), `sampleField` in
  `static/js/map/particles.js` blends the corners that are water instead of giving up, so
  particles run up to the model's coastline. Only where all four corners are land is there no
  current.

## Alternatives

- **The model's land mask alone:** at 1/12° (about 9 km) it misses small islands; Grand Cayman
  has no land cell at all.
- **A coarse land dataset** (Natural Earth): too rough at the zooms where divers look at a reef.
- **Clipping the drawn trails with the mask on every frame:** the particle canvas is shared with
  wind, which must not be clipped. Keeping each step on water does the same for currents.
- **Esri's vector basemap:** its terms are less clear than OpenFreeMap's open
  OpenMapTiles/OpenStreetMap licence.

## Evidence

- Frank, 2026-12-01: "do the wave particles not plot around land?", then a screenshot with
  current particles across West Bay and Seven Mile Beach: "im getting current particles across
  land".
- Live, 2026-12-01:
  - The served current grid for -82..-81, 19..20 (13 × 13 cells, 18:00 UTC) had 0 land cells
    among the 15 over Grand Cayman (19.25–19.42 N, 81.42–81.08 W).
  - OpenFreeMap's TileJSON lists a `water` layer (fields `class`, `brunnel`, `intermittent`) at
    zoom 0–14. Its tiles answer with `access-control-allow-origin: *`.
- Headless Chrome on a copy of Frank's log, current particles on over Grand Cayman at zoom 11.6:
  - Painted pixels in 15-pixel boxes over four samples: George Town 0, Seven Mile Beach inland 0,
    the island's middle 0, West Bay (between the canals and North Sound) 16. At sea: 184 and
    275.
  - OpenFreeMap appeared in the attribution, and there were no JS errors.
- Tests:
  - `tests/js/map-ui/watermask.test.mjs`: the mask lookup, and polygon and multipolygon rings
    with holes.
  - `tests/js/map-ui/particles.test.mjs`: blending the water corners; all land gives none.
  - `tests/test_ocean_particles.py` and `tests/test_ocean_layers.py`: `water_only` on both
    entries.
