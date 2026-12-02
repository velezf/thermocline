Recorded 2026-12-02 for the dive outlook (ADR 0050), around Bonaire: a lee-shore point
(12.22 N, 68.356 W, just off the west coast) and a windward point (12.22 N, 68.195 W, just
off the east coast) under the same wind.

- `tiles/<z>-<x>-<y>.pbf`: OpenFreeMap vector tiles (planet build `20261122_124456_pt`),
  stripped to their `water` layer (the layer's bytes unchanged, the other layers dropped).
  Zoom 12 within 7 km and zoom 8 within 52 km of both points. Data © OpenStreetMap
  contributors (ODbL), tiles © OpenMapTiles, served by OpenFreeMap.
- `tilejson.json`: a minimal TileJSON pointing at those tiles (handwritten).
- `ww3_bonaire.json`: ERDDAP `NWW3_Global_Best` (WaveWatch III) `Thgt`, `Tper`, `Tdir`,
  12.0–12.5 N, 291.5–292.0 E, from 2026-12-02T00:00Z to the dataset's last step
  (2026-12-08T18:00Z), as served by PacIOOS `ww3_global` after CoastWatch's redirect.
- `gfs_bonaire.json`: PacIOOS ERDDAP `ncep_global` (GFS) `ugrd10m`, `vgrd10m`, same box,
  2026-12-02T00:00Z to 2026-12-09T15:00Z.
