# 0025: A hosted friends test runs one copy per person; multi-user is built only when a feature needs cross-user data

Status: proposed 2026-11-30; finalised 2026-12-03 when hosting work began:
- **Accepted:** decisions 1 (Garmin import first) and 3 (share links as a cheap test).
- **Superseded:** decisions 2 (one copy per person) and 4 (multi-user later) are superseded by
  ADR 0055 (one shared database) and ADR 0054 (hosting).

## Context

Frank wants friends to try thermocline. They dive with Garmin watches. Longer term he
pictures a hosted app with logins, where everyone has their own log, plus a social layer
like Strava. The app is single-user by design (ADR 0002): one SQLite database, no
accounts, app-wide settings, one AIS watch area (ADR 0013).

## Decision

1. **Garmin `.fit` import comes first.** Garmin users can load nothing today: import is
   Shearwater-only (ADR 0001) and there is no manual entry. It is built against real
   files from a friend, through the Garmin parser already in the pinned libdivecomputer
   (`DC_FAMILY_GARMIN`), the way the Shearwater import was proven on Frank's export.
2. **A hosted friends test runs one copy of the app per person** on one server: the same
   code, a separate database each, each behind its own login and HTTPS at a reverse
   proxy. No data-model change; nobody can see another person's data, by construction.
3. **Social demand is tested cheaply first,** with read-only share links to a dive or a
   trip. Friends sending each other links is the signal, and shows which sharing model
   they want (follows, friends, shared trips).
4. **Multi-user (accounts and everyone's data in one database) is built when the first
   of these holds:**
   - a feature must read two people's data together: a feed, follows, kudos or comments,
     "friends who dived here", a shared site list;
   - per-person copies become an operational burden (roughly past 10 people: upgrades
     and backups per copy);
   - strangers, not invited friends, should be able to sign up.

## Alternatives

- Build multi-user now: rebuilds the data layer (sizes below) before knowing which
  social features friends use, so the sharing model may be guessed wrong.
- Each friend runs their own copy (a Docker image, or the native install in the README):
  no hosting duties for Frank, but setup per friend and no path to a social layer.
- One shared copy without logins: every friend's dives land in one logbook.

## Evidence

- Size of the multi-user rebuild, measured 2026-11-30 on `main`: 9 tables with no owner
  (`setting`, `import_source`, `trip`, `site`, `dive`, `sample`, `raw_log`,
  `conditions_snapshot`, `photo`; `poi` stays shared); about 66 SQL statements on them,
  in `api` (28), `logbook` (21), `importers` (8), `ocean` (5) and `export` (4); app-wide
  pieces that become per-user or shared: the units setting, the single AIS watch area
  (ADR 0013), the Nominatim throttle (ADR 0008).
- Garmin parser coverage at `LIBDC_COMMIT`: Descent G1, G2, Mk1, Mk2(i), Mk2 S, Mk3(i),
  X50i and the fēnix 8 line (`vendor/libdc/src/garmin-models.h`). Each FIT file is
  expected with the 24-byte name prefix the library's USB download adds
  (`FIT_NAME_SIZE`, `vendor/libdc/src/garmin.h`). Not yet verified on a FIT file exported
  from Garmin Connect.
- Discussion with Frank, 2026-11-30 (this ADR records it; he asked for no work yet).

## Consequences (once hosting starts)

- Frank holds friends' data: backups, security, and the privacy of their dive locations.
- Uploaded files reach libdivecomputer, which is C; parse them in a separate, restricted
  process, not inside the web process.
- Third-party terms change for a hosted app: Nominatim's public server allows at most one
  request per second and no heavy use (ADR 0008); Esri's keyless basemap (ADR 0017) is
  meant for light use, so check its terms (likely an ArcGIS developer key or another
  basemap); aisstream allows 3 connections per IP, so one shared relay rather than one
  per copy.
- Logins bring cookies, so the upload form (`POST /import`) needs CSRF protection.
- Host on a small cloud server rather than the home network or the Pi.
- Open question: whether trimmed copies of a friend's `.fit` files may be committed to the
  public repo as test data (it publishes that watch's serial, the dive date and profile,
  as Frank's Peregrine fixture does, ADR 0011), or stay local only.
- A dive recorded by two computers (a friend's Garmin and Frank's Peregrine, or Frank
  wearing both later) should become one dive; this is the same feature as merging the
  Peregrine's split dives (RESUME follow-ups).
