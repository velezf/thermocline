# 0001: Import from the Shearwater Cloud database export, parsed with libdivecomputer

Status: accepted, 2026-11-29

## Decision

The primary import is the Shearwater Cloud "export whole database" SQLite file. Dive
metadata comes from `dive_details`; profiles come from `log_data.data_bytes_1`
(`format = 'sw-pnf'`), which holds a little-endian uint32 length followed by a gzip
stream of the raw computer log, the same bytes a Bluetooth download returns. That log is
parsed with Subsurface's libdivecomputer fork (pinned in `scripts/build-libdc.sh`), loaded
from Python with ctypes. Each dive's identity is `<serial>:<fingerprint>`, where the
fingerprint is the 4 bytes at offset 12 of the log, the same bytes libdivecomputer and
Subsurface use, so re-imports are idempotent. The raw log is kept in `raw_log`.

## Alternatives

- UDDF / CSV export: reported to drop gas definitions and shift columns (Subsurface list,
  2023, 2025).
- `dive_log_records` rows: empty in current exports (0 rows in Frank's 2026-11 export; 78
  dives all in `log_data` as `sw-pnf`). Older exports used it; supported later if needed.
- Building Subsurface headless: pulls in Qt for one parser.

## Evidence

- Subsurface `core/import-shearwater.cpp` (`shearwater_cloud_log_data`), read 2026-11-29.
- Spike 2026-11-29: libdivecomputer parsed the newest dive of the export (Peregrine,
  model 9): 2682 s, 29.2 m, 275 samples (time, depth, temperature, CNS, deco/NDL, gas mix).
