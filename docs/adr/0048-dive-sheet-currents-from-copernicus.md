# 0048: The dive sheet's current comes from the Copernicus model, at the dive's hour

Status: accepted, 2026-12-01

## Decision

- **The model current.** When a Copernicus Marine login is set (ADR 0045), a dive's conditions
  snapshot reads the surface current from the same Copernicus field as the map's current
  particles (`particles.CURRENTS`, through `open_cmems`). This applies to dives from that
  field's first date (June 2022). With ADR 0047 that field is the hourly product.
  - **Place:** the model cell nearest the site that is water, within 0.2° (about two cells,
    `COPERNICUS_NEAR_DEG` in `ocean/conditions.py`). Reefs sit next to land, and the 1/12°
    model's coast cells are often land.
  - **Time:** the model step nearest the dive's start.
    - `start_local` is the computer's wall clock with no zone, so it is taken as nautical
      time, with a UTC offset of longitude / 15, rounded.
    - That matches civil time in Grand Cayman and Roatán (UTC−5, UTC−6). It is an hour out in
      places on summer time, such as the Keys in summer.
    - The moon keeps its own rule (`start_local` as UTC), where an hour makes no difference.
  - **Source:** it records the dataset, `time_used`, the cell's position and a note. There is
    no URL, as the toolbox has no public query link.
- **NOAA as the fallback.** NOAA's `nesdisSSH1day` (geostrophic currents from altimetry) stays
  for:
  - dives before June 2022;
  - logs without a login;
  - any dive where the model fails or has no water near the site. The failed attempt is
    listed under `tried`.
- `flask capture-conditions` and `POST /api/dives/<id>/conditions` both go through `capture`,
  so both get this. `GET /api/conditions` uses it too, at noon UTC.

## Alternatives

- **Keep `nesdisSSH1day`:** its newest day was 28 Sep 2026 when checked on 2026-12-01, so
  dives after early October get no current. It also leaves out the wind-driven part, and is
  daily at 0.25°.
- **Treat `start_local` as UTC** (as for the moon): for an hourly field it would read the
  current five or six hours from the dive in the Caribbean.
- **Interpolate between cells:** next to land, half the corners are land; the nearest water
  cell is simpler and says which cell answered.

## Evidence

- RESUME, 2026-12-01: "The dive sheet's conditions take currents from NOAA `nesdisSSH1day`,
  whose newest day was 28 Sep 2026 … Move it to the Copernicus currents". Frank: "lets move
  on all three resume items".
- Live, 2026-12-01, on a copy of Frank's log with the login in `.env`: capturing West End
  Wall, Roatán (14 Aug 2026, 10:20 wall clock, so 16:20 UTC) gave 0.444 m/s (0.86 kn) toward
  280.2°.
  - The cell was 16.25, −86.5833, about 3 km from the site.
  - It came from the 6-hourly field at 18:00 UTC, the nearest step before ADR 0047; with the
    hourly field it is 16:00.
  - The dive page listed the dataset as the current's source.
- Frank's log had 61 dives with a site and no snapshots yet, so nothing stored changes until
  `flask capture-conditions --missing` runs.
- Tests (`tests/test_ocean_conditions.py`):
  - the nearest water cell and the dive hour in nautical time;
  - the fallback to NOAA when the model fails or has no water nearby;
  - dives before the model;
  - capture with the login and the injected opener.
