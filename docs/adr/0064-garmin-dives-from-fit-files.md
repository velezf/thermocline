# 0064: Garmin dives come in as the watch's own .fit files, and open the picker at their GPS fix

Status: proposed, 2026-12-15

## Decision

- **`/import` takes Garmin `.fit` files,** the `.zip` files Garmin Connect wraps them in, and
  Shearwater exports, several at once. The bytes say what a file is, never its name.
  `flask import-dives PATH...` does the same; `flask import-shearwater` stays.
- **libdivecomputer reads the profile,** through the Garmin parser at the pinned
  `LIBDC_COMMIT`. A watch it doesn't know is read as its "FIT file import" model and logged as
  "unknown model N".
- **Our own small reader** (`importers/garmin.py`) reads what is around the profile: serial,
  start time, dive number, GPS fix, whether the file is a dive at all, and its checksum.
  libdivecomputer ignores the checksum. It also means a known dive is recognised without
  parsing it (ADR 0005), and that a newer libdivecomputer can't change a dive's identity.
- **Identity** is `<serial>:<start time hex>`, the start in FIT time (UTC). Files with no
  serial are refused.
- **The GPS fix is kept, never turned into a site.** `dive.gps_lat` and `gps_lon` (migration
  5) hold where the dive started, else where it ended: a watch often has no fix until it
  surfaces. `GET /api/suggest-view` answers with it (reason `gps`) for a dive with no site,
  and the Inbox opens there. The diver still picks the site (ADR 0007).
- **Put right on the way in:** libdivecomputer's Garmin clock starts at 1 s, so a second is
  taken off; moments that carry only an event are not samples; the watch's 0 for "no stop"
  and "no time to surface" is stored as nothing, or the Subsurface export would say every
  sample was in deco.
- **One bad file doesn't stop the others.** Each file is its own transaction and its own
  locked-down worker (ADR 0059), with one backup before them all. The page says what was added
  and which files were not, and why.
- **Real Garmin files are never committed.** The test file is an invented dive, written byte by
  byte by `tests/fitfile.py`. `tests/test_import_garmin_real.py` runs on a local folder named by
  `THERMOCLINE_FIT_DIR`, and skips without it. This settles ADR 0025's open question.

## Alternatives

- **Garmin's FIT SDK for Python** instead of libdivecomputer: a second parser to keep, under
  its own licence, for values that came out the same (Evidence).
- **Committing a trimmed real file,** as for the Peregrine (ADR 0011): these dives are a
  colleague's, and the repo is public. A FIT file also carries the wearer's profile.
- **Making a site from the GPS fix:** it is where the diver surfaced, which after a drift dive
  is not the site, and it would fill the shared catalog (ADR 0055) with near-duplicates.
- **Storing both the entry and exit fix:** nothing uses the second yet, and `raw_log` keeps the
  whole file.

## Evidence

Thirteen dives from one Descent Mk2i, exported from Garmin Connect by a colleague,
read on 2026-12-15:

- A plain file parses as it is. The 24-byte name that ADR 0025 expected in front is added only
  by libdivecomputer's USB download, as the fingerprint; the parser doesn't want it.
- Against Garmin's own decoder (`garmin-fit-sdk`), every depth sample of every dive is equal,
  and so are duration, maximum and average depth, gas and start time.
- 11 of 13 have a GPS fix: 11 where the dive ended, 2 also where it started.
- All 13 uploaded together in 3.5 s; a second import adds nothing.
- On Linux arm64, with the seccomp filter in force and no network: 1409 passed, 7 skipped (the
  serve-script tests, which need `lsof`), the real files included.
- 4,000 randomly damaged files with a valid checksum: each was read or refused, with no crash.
- The invented test file passes Garmin's own integrity check. It also showed that a message
  stamped with the same second as a sample blanked that sample; `libdc.py` now keeps it.

## Consequences

- **Only one watch model has been proven,** on single-gas open-circuit dives with no deco and no
  tank transmitter. Multi-gas, CCR, freediving sessions and tank pressure go through the same
  parser, untried.
- Garmin records temperature in whole degrees, so temperature by depth (ADR 0063) is coarse.
- The watch samples about once a second, so a dive holds roughly ten times a Peregrine's samples.
- Some Garmin dives are short logs minutes apart; the "Combine?" hint (ADR 0051) covers them.
- `raw_log` keeps the whole file, including the wearer's profile as the watch wrote it. It is the
  owner's row, like everything else they import.
