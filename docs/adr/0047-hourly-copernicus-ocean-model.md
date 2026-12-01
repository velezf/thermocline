# 0047: The Copernicus layers use the hourly model and show the current hour

Status: accepted, 2026-12-01. Supersedes ADR 0045's 6-hourly currents dataset (its toolbox,
login and areas stand).

## Decision

- **One hourly product for all Copernicus layers:** `cmems_mod_glo_phy_anfc_0.083deg_PT1H-m`
  (global analysis and forecast, 1/12°, hourly means stamped on the hour, June 2022 to ten
  days ahead). It is used by:
  - a new raster layer, **Sea temperature, hourly (Copernicus model)** (`sst_model`, surface
    `thetao`, `cmap:thermal,range:0/32`), under Temperature beside MUR;
  - **Surface current speed** and **direction** (`sea_water_velocity`);
  - **current particles** (`uo`, `vo` through the toolbox).
- **The latest is the current UTC hour, a past day is noon UTC.** The model runs ahead, so
  the hour at or before now always has values. `build_layers` takes `now`. Hourly layers
  carry `valid` (the hour they show), and the layer row shows it ("1 Dec 22:00 UTC").
- **MUR stays** as the satellite sea temperature (observed, 1 km, about two days behind). The
  model layer is the timely one, and is modelled, not observed.

## Alternatives

- **The 6-hourly currents product** (`…cur_anfc_0.083deg_PT6H-i`, ADR 0045): up to 6 hours
  old, and it has no temperature.
- **The daily product** (`…_P1D-m`): a day's mean, no closer to now than MUR is useful.
- **NOAA GOES-East hourly sea temperature:** observed, but gaps under cloud, and Americas
  only.

## Evidence

- Frank, 2026-12-01: "wind, currents, and sea temps with a focus on as much timelyness as
  possible", then "lets move on all three resume items".
- Live, 2026-12-01 at 22:00 UTC:
  - WMTS tiles of `…PT1H-m_202406/thetao` (`cmap:thermal,range:0/32`) and
    `/sea_water_velocity` (`cmap:speed`, `vectorStyle:vector`) for `TIME=2026-12-01T22:00:00Z`
    answered 200 `image/png`.
  - `GetLegend` (JSON) for the thermal style reported `valueMin` 0, `valueMax` 32 and a
    256-colour map. The legend's nine colours are sampled from it.
  - The toolbox, asked for 22:00:00, returned exactly `2026-12-01T22:00:00` (13 × 13 cells
    off Grand Cayman, surface level 0.494 m).
- Tests:
  - `tests/test_ocean_layers.py`: the hour for the latest and noon on a past day, the
    `sst_model` layer and its legend, and `valid` in the layer shape.
  - `tests/test_ocean_particles.py`: the hourly dataset and slot.
  - `tests/js/map-ui/layers.test.mjs`: `layerStamp`.
  - `tests/js/map-ui/deeplink.test.mjs`: Windy's sea temperature for `sst_model`.
