# RESUME

Live status for thermocline. Update as work lands.

## Status (2026-12-15)

Public at https://github.com/velezf/thermocline (MIT, `LICENSE`); `main` tracks `origin`.
All streams below are merged into `main`; the suite is green (pytest, `node
tests/js/map-ui/index.js`, `node --test 'tests/js/logbook/*.test.js'`, `node --test
'tests/js/auth/*.test.mjs'`, `ruff check`,
`ruff format --check` since the one-time reformat of 2026-12-03). Since 2026-12-04 CI
(`.github/workflows/ci.yml`) runs those checks on every push and pull request, with
libdivecomputer built, and builds and smoke-tests the ARM container image
(`scripts/smoke-image.sh`).
On Frank's Mac libdivecomputer is built at `LIBDC_COMMIT` and the libdc-marked tests run
(no skips). Frank's Shearwater export imports end to end: 78 dives, a re-import adds 0,
all 78 start in the site inbox (the export has no location text). The log can leave
(Subsurface XML export) and backs itself up (daily while in use, before imports).
Several dives can be moved to an existing site or edited together from the logbook; dives can
be titled, tagged (with PADI's specialty dives offered) and grouped into trips and courses,
which head their runs of dives on the logbook list. Sites group Country → Area → Site on
`/sites`, where a selected site can be edited. The logbook's Data tab (`/data`) downloads a
verified copy of your own data to keep somewhere else.
Accounts (stream 3, merged 2026-12-04, ADR 0055): every personal row has an owner (the log
from before is account 1, an admin), every route needs a signed-in account and shows only its
own rows (`tests/test_isolation.py` calls every route as another account), and sites are a
shared catalog with private ones and per-person wishlist and notes. Account 1 is "Frank"; on
2026-12-04 he added a passkey ("MacbookNeo") and `THERMOCLINE_LOCAL_ACCOUNT` (ADR 0058) was
taken out of `.env`, so the Mac signs in with Touch ID at `http://localhost:8787/` (tests
still use the local account).
Passkeys (stream 4, ADR 0056): sign-in with no username, invitations and recovery links
(`flask users invite|recover`), server-side sessions, the cross-site check and per-address limits,
the audit log; pages `/signin`, `/invite`, `/recover`, `/account` (server side merged 2026-12-04,
the pages with stream 4's second branch). The database is versioned
(`PRAGMA user_version`, `src/thermocline/migrations/`); Frank's was migrated 0 → 3, then
3 → 4 (passkeys), on 2026-12-04, each after a backup.
Imports read the uploaded file in a separate, locked-down worker process (stream 5,
`feat/import-sandbox`, merged 2026-12-05, ADR 0059): the web process never loads libdivecomputer, and on
Linux the worker can't open files, use the network or run programs once it holds its input.
**Garmin import (stream 7, ADR 0064), merged 2026-12-15:** Garmin `.fit` files and Garmin Connect's `.zip`, several at once, and the Inbox
opening at the dive's GPS fix. It carries migration 5.
**Buddies, first part (stream 9, ADRs 0057, 0065), merged 2026-12-15:** buddy requests, who may see
each dive (buddies, by default), a buddy's dives read-only (migration 6, which runs on the server's
database at its deploy). **Dives done together (ADR 0066), merged 2026-12-15:** "Dived with Ben?", agreed by both (migration 7,
which runs on the server's database at its deploy). **Trips shared with buddies (ADR 0067), merged 2026-12-15:**
open to buddies by default like dives, showing only their shared dives (migration 8, which runs on the
server's database at its deploy). Next: the match's thresholds, once there are real pairs.
On 2026-12-15 `feat/garmin-import` was deployed (the server's database is at version 5, 78 dives)
and two people were invited, to test the social features; their links end on 2026-12-22.
ADRs 0001–0057, 0059, 0062 and 0063 are accepted; 0025 in part; 0058, 0060, 0061, 0064 and 0065 proposed
(index: `docs/adr/README.md`).
A dive's page draws temperature by depth beside the profile and marks the thermocline when
the dive passed through one (ADR 0063, built 2026-12-07); in Frank's log one dive has one.
A public front page (`/welcome`, ADR 0062, built 2026-12-06) says what Thermocline is to anyone
not signed in, who is sent there from the bare home address; it shows invented dives only.
**`feat/infra` (stream 6) merged into `main` on 2026-12-05:** the CDK app in `infra/` (two
stacks), the server's side of a deploy in `deploy/` (shipped in the image), and CI's GHCR push
and gated deploy job; how it all works is ADR 0060. The IAM policies were simulated before the
deploy, at Frank's request (`infra/iam/README.md` "Checks"). **Both stacks and the app were
deployed on 2026-12-05; `https://thermocline.blue` answers,** with Frank's log on the
server. Where things stand is in "Next" below.
ADRs 0054–0058 plan hosting for invited friends; see "Hosting plan".
Live ships are enabled (`AISSTREAM_API_KEY` in the gitignored `.env`); see "Verified live". The
map's pill shows the relay's state (ADR 0042); on 2026-12-01 it mostly read "retrying" (the
handshake timing out), with live spells Frank saw.
Dive spots: POIs were fetched on 2026-12-01 for Bonaire, Key Largo, Grand Cayman and the
Williston springs (158 stored); TheDiveAPI is enabled (`RAPIDAPI_KEY` in `.env`, free plan,
20 requests a day) and fills an area from **Find dive spots here**, in the Inbox and the map's
Places group, whose toast says how many requests are left (ADRs 0041, 0042). The same key
brings dive operators from World Dive Centres (one request per press; free plan 20 a month,
ADR 0043).

## Streams (all merged and CLOSED: each worktree and branch removed after integration)

| Stream | Branch | Package |
|---|---|---|
| Dives/sites/settings API | `feat/api` | `thermocline.api` |
| Live ships relay | `feat/ais` | `thermocline.ais` |
| Shearwater import | `feat/shearwater-import` | `thermocline.importers`, `thermocline.libdc` |
| Points of interest | `feat/pois` | `thermocline.pois` |
| Logbook, journal, trips | `feat/logbook` | `thermocline.logbook` |
| Ocean layers + conditions | `feat/ocean` | `thermocline.ocean` |
| Map + site picker | `feat/map-ui` | `thermocline.web` |
| ADRs 0003–0020 | `docs/adrs` | `docs/adr/` |
| Sheet sources as a short list | `fix/logbook-conditions-sources` | `thermocline.logbook` |
| Change site from the sheet | `feat/change-dive-site` | `thermocline.logbook`, `.web`, `.api` |
| libdc build script final check | `fix/build-libdc-final-check` | `scripts/` |
| Backups | `feat/backup` | `thermocline.backup` |
| Subsurface XML export | `feat/export-subsurface` | `thermocline.export` |
| Site add/edit from the map | `feat/site-editing` | `thermocline.web`, `.api` |
| Friends test plan (ADR 0025, proposed) | `docs/adr-0025-friends-hosting` | `docs/adr/` |
| World Topo fills inland gaps | `fix/basemap-inland-placeholder` | `thermocline.web`, `.logbook` |
| GEBCO hands off to NOAA charts | `feat/charts-basemap` | `thermocline.web` |
| Reef zones (Allen Coral Atlas) | `feat/reef-zones` | `thermocline.web` |
| Picker suggests your sites | `feat/site-suggestions` | `thermocline.web` |
| Batch edit in the logbook (ADR 0029) | `feat/batch-edit` | `thermocline.logbook`, `.api` |
| Courses, PADI tags, dive titles (ADRs 0030–0032) | `feat/courses-and-tags` | `thermocline.logbook`, `.api`, `.db` |
| Site areas (ADR 0033) | `feat/site-areas` | `thermocline.api`, `.logbook`, `.web` |
| Data tab and backup download (ADR 0034) | `feat/data-export` | `thermocline.backup`, `.logbook` |
| Streets basemap, OpenStreetMap (ADR 0035) | `feat/streets-basemap` | `thermocline.web` |
| Subsurface export only on the Data tab (ADR 0036) | `feat/logbook-no-export-button` | `thermocline.logbook` |
| Trip headers and Add to trip on the logbook (ADR 0037) | `feat/logbook-trip-headers` | `thermocline.logbook` |
| Satellite zoomed in: Clarity over current imagery (ADR 0038) | `fix/satellite-zoomed-in` | `thermocline.web` |
| Edit a site on the sites page (ADR 0039) | `feat/sites-page-edit` | `thermocline.logbook` |
| Hiding dived sites hides their halos (`siteFilters`) | `fix/sites-halo-filter` | `thermocline.web` |
| GPS coordinates in the Inbox search (ADR 0040) | `feat/inbox-coordinates` | `thermocline.web` |
| Find dive spots here; TheDiveAPI POI source (ADR 0041) | `feat/find-dive-spots` | `thermocline.web`, `.pois` |
| Ship status pill; Find dive spots on the map (ADR 0042) | `feat/map-spots-and-ships` | `thermocline.web`, `.ais`, `.pois` |
| World Dive Centres POI source (ADR 0043) | `feat/worlddivecentersapi` | `thermocline.pois`, `.web` |
| Collapsible Layers sections on the map | `feat/collapsible-layer-groups` | `thermocline.web` |
| Wind particles (GFS) and Open in Windy (ADR 0044) | `feat/windy-and-wind-particles` | `thermocline.ocean`, `.web` |
| Ocean temperature legends in °F for imperial units | `feat/fahrenheit-legends` | `thermocline.ocean`, `.web` |
| Current particles from Copernicus Marine (ADR 0045) | `feat/current-particles` | `thermocline.ocean`, `.web` |
| Current particles stay on water (ADR 0046) | `fix/particles-to-the-coast` | `thermocline.ocean`, `.web` |
| No black band on the Ocean map near zoom 10 (World Topo from map zoom 10) | `fix/ocean-black-band` | `thermocline.web`, `.logbook` |
| Particle legends in knots (currents always, wind for imperial) | `feat/knots-legends` | `thermocline.ocean`, `.web` |
| Hourly Copernicus layers and model sea temperature (ADR 0047) | `feat/hourly-ocean-model` | `thermocline.ocean`, `.web` |
| Dive-sheet currents from Copernicus at the dive's hour (ADR 0048) | `feat/dive-currents-copernicus` | `thermocline.ocean` |
| Model sea temperature coloured 68–90 °F (ADR 0049) | `feat/sst-model-fahrenheit` | `thermocline.ocean`, `.web` |
| Start and stop scripts (`scripts/serve.sh`, `scripts/stop.sh`) | `feat/serve-scripts` | `scripts` |
| Dives entered by hand; the export marks them "manually added dive" (ADR 0052; parallel agent) | `feat/manual-dive-entry` | `thermocline.api`, `.logbook`, `.export` |
| Combined dives: the logs of one dive as one row, counted once (ADR 0051; parallel agent) | `feat/combined-dives` | `thermocline.logbook`, `.api`, `.backup` |
| Dive outlook: a three-day call per site from the forecast and its exposure (ADR 0050; parallel agent) | `feat/dive-outlook` | `thermocline.outlook`, `.web` |
| Small follow-ups: no wave height inland, surface-only Copernicus requests from one reader, "Entered by hand" on the combined view | `fix/small-follow-ups` | `thermocline.ocean`, `.outlook`, `.logbook` |
| A combined dive takes more logs ("29–32"); the logbook keeps its place after Combine and the batch actions (ADR 0053) | `feat/combine-extend` | `thermocline.logbook` |
| Browser icon: a thermocline temperature profile, SVG with PNG copies for `/favicon.ico` and the home screen | `feat/favicon` | app factory, `templates/base.html` |
| Hosting plan (ADRs 0054–0057), AWS setup guide, least-privilege IAM policies | `docs/hosting-plan` | `docs/adr/`, `docs/aws-setup.md`, `infra/iam/` |
| IAM policies paste as they are (`*` for the account, trust made by the console) | `fix/iam-paste-ready` | `infra/iam/`, `docs/aws-setup.md` |
| One-time `ruff format` (45 files, formatting only) | `chore/ruff-format` | `src/`, `tests/` |
| CI on GitHub Actions; the container image (gunicorn, libdivecomputer, an allowlist of what goes in) and its smoke test | `feat/ci` | `.github/workflows/`, `Dockerfile`, `gunicorn.conf.py`, `scripts/smoke-image.sh` |
| A public front page at `/welcome`; signed out, the bare home address leads there (ADR 0062) | `feat/front-page` | `thermocline.web`, `.auth`, `templates/base.html` |
| Temperature by depth beside the profile, with the thermocline marked (ADR 0063); no tooltips over the front page's drawings | `feat/thermocline-chart` | `thermocline.logbook`, `.web` |
| Garmin `.fit` and `.zip` import, several files at once; the Inbox opens at a dive's GPS fix (ADR 0064, migration 5) | `feat/garmin-import` | `thermocline.importers`, `.api`, `.web`, `.migrations` |
| Buddies, first part: requests, who may see each dive, a buddy's dives read-only (ADR 0065, migration 6) | `feat/buddies` | `thermocline.buddies`, `.api`, `.logbook`, `.migrations` |
| Dives done together: matches on demand, agreed in pairs, depth lines on one chart (ADR 0066, migration 7) | `feat/dives-together` | `thermocline.buddies`, `.logbook`, `.migrations` |
| Trips shared with buddies: the trip's audience, journal apart, dates and count from shared dives only (ADR 0067, migration 8) | `feat/share-trips` | `thermocline.buddies`, `.logbook`, `.migrations` |
| Accounts: versioned migrations; an owner on every personal row; private by default and the local account (ADR 0058); isolation tests over every route; "my data"; shared sites with private ones and `site_note` | `feat/accounts` | `thermocline.migrations`, `thermocline.auth`, every feature's queries, `api/siteaccess.py` |
| Passkeys, server side: migration 4; sign-in, invitation and recovery links, sessions, passkey management, the cross-site check, rate limits, the audit log; tested through a software authenticator (`tests/softauthn.py`) | `feat/passkeys` | `thermocline.auth` |
| Passkeys, pages: `/signin`, `/invite`, `/recover`, `/account`; signed-out pages go to sign-in; your name in the top bar; `static/js/auth/` and its `node --test` suite | `feat/passkey-pages` | `thermocline.auth`, `templates/auth/`, `static/js/auth/` |

Per-stream design notes, assumptions and limitations: `.claude/agent-notes/<stream>.md`
(the first eight streams; later ones are described in their ADRs and commits).

## Integration decisions (2026-11-30)

- Logbook mini map now uses `thermocline.web`'s MapLibre pin and basemap (ADR 0016).
- Inbox search: typing searches your sites and the local POI table; place search
  (Nominatim) runs only on Enter (ADR 0008, usage policy).
- `docs/api.md`: deep link `/?site=&lat=&lon=`; conditions POST replaces the snapshot;
  `sog_kn` is the one non-SI field.
- The sheet's conditions sources are a collapsed list (label, linked dataset, nearest-day
  flag); the full provenance stays in `sources_json` and the API.
- A conditions snapshot belongs to a place: moving a dive to another site (ADR 0021),
  moving its site more than 1 km or deleting the site (ADR 0024) drops it.
- Backups (ADR 0022) and the Subsurface export (ADR 0023) are the two ways out of the app; the
  Data tab offers both, the backup as a download made in a temp folder (ADR 0034); the logbook
  header has no export button (ADR 0036).
- Basemaps are one layer table (`basemapLayers` in `static/js/map/basemaps.js`): Ocean with World
  Topo filling inland gaps (ADR 0026) from map zoom 10, where the 256-px ocean tiles reach z11 and
  stop outside US coasts (the map was black between zoom 10 and 11 until 2026-12-01); GEBCO handing off to NOAA charts from z11 (ADR 0027);
  reef zones above the ocean rasters and below POIs/sites (`layerorder.js`, ADR 0028); Streets is
  OpenStreetMap on its own, for inland sites (ADR 0035); Satellite is Esri's Clarity imagery over
  current World Imagery from zoom 11, and missing tiles stretch the last real one (ADR 0038).
- The site picker lists your sites ranked for the dives being placed: used that day, that
  trip (`TRIP_DAYS`), recently, then the rest (`siteSuggestions` in
  `static/js/map/placing.js`); one click places all selected dives. `/inbox?dives=` opens it
  on a given list of dives (contract: `docs/api.md`).
- The logbook selects dives (shift-click ranges, select-all over the filtered rows) for
  batch **Change site** (the picker on those dives) and **Edit details**
  (`POST /api/dives/edit-bulk`): blank keeps each dive's value, tags are added, one
  transaction (ADR 0029).
- Courses (a PADI class, say) group dives without merging them, through `course_dive`, separate
  from trips; the logbook puts a header over each run of a course's dives and its batch bar adds
  dives to a course (ADR 0030). Trips head their runs the same way, with any course's header
  inside, and Add to trip sits beside Add to course (ADR 0037). Tags stay free text; your tags and PADI specialty dives are
  offered as chips, and a row's tag filters the list (ADR 0031).
- Startup adds columns `schema.sql` declares that an existing database lacks (`add_missing_columns`
  in `db.py`, ADR 0032); first use `dive.title`, shown on the sheet only.
- Sites carry `area` and `country` (ADR 0033): a new site takes the nearest named site's
  (within `AREA_NEAR_M`), else Nominatim's municipality/town and country; `/sites` groups
  Country → Area → Site, sets an area on many sites and renames areas.

## Verified live (2026-11-30, from the Mac)

unpkg MapLibre pin (both SRI hashes match); Esri ocean, reference and imagery tiles; GEBCO
WMS; NASA GIBS; Copernicus WMTS currents (speed and arrows); all with CORS and rendered in
Chrome with no failed requests. Nominatim search and reverse; NOAA ENC Direct; Wikidata
SPARQL; NOAA ERDDAP point values including WaveWatch III (about 20 s per conditions
lookup, nine serial queries). Esri World Topo; NOAA Maritime Chart Service exports (feet and
metres); Allen Coral Atlas vector tiles (CORS `*`). NOT verified: Overpass (public instance
answered "at capacity" twice) and aisstream: with the key installed, its stream host completes
TLS but never answers the WebSocket handshake (relay and a standalone client both time out;
`~/code/papercuts.md`, 2026-11-30), so real ship messages have not been parsed yet. Exact URLs per source: the
`pois`, `ocean`, `ais`, `api` and `map-ui` agent notes.

## Hosting plan (ADRs 0054–0057, accepted 2026-12-03)

The app is going online for invited friends:

- **Hosting:** one EC2 instance in Frank's existing AWS account, built with CDK, deployed by
  a least-privilege IAM user, at `thermocline.blue` (ADR 0054).
- **Data:** one shared database with an owner on every personal row, and sites as shared
  places (ADR 0055).
- **Sign-in:** passkeys, by invitation only, working on PCs and phones (ADR 0056).
- **Social:** buddies, and dives done together (ADR 0057).

Streams run in this order, each on its own branch. Stream 1 merged 2026-12-03, streams 2–4 on
2026-12-04, stream 5 on 2026-12-05; the rest have not started. The order changed on
2026-12-04 (Frank): there is no Garmin file yet, so the infrastructure and the first deploy
come next and the Garmin import becomes the first change deployed to production; the import
worker comes before the deploy (ADR 0054 required it before go-live).

| # | Stream | What it delivers |
|---|---|---|
| 1 | `chore/ruff-format` | A one-time `ruff format`, so CI can enforce formatting (merged 2026-12-03) |
| 2 | `feat/ci` | GitHub Actions (pytest with libdivecomputer built, ruff, both JS suites); Dockerfile with gunicorn (merged 2026-12-04; the image is built and checked, not yet pushed anywhere) |
| 3 | `feat/accounts` | Versioned migrations; `user` table, owners on personal rows, shared sites with `site_note`; two-account isolation tests; private by default (ADR 0055) (merged 2026-12-04; sign-in until passkeys is ADR 0058's local account) |
| 4 | `feat/passkeys` | Invites, passkey sign-in, server-side sessions, same-origin check, audit log (ADR 0056) (merged 2026-12-04 in two branches, `feat/passkeys` and `feat/passkey-pages`) |
| 5 | `feat/import-sandbox` | Uploads read in a separate, locked-down worker process: no secrets, no database, seccomp on Linux, limits, a checked answer; upload size limit (ADR 0059) (merged 2026-12-05) |
| 6 | `feat/infra` | `infra/` CDK app: governance stack (budget, anomaly monitor, GitHub OIDC) and app stack; the deploy workflow, which pushes the image to GHCR and deploys it by digest (ADR 0054); the first deploy (merged 2026-12-05, ADR 0060; stacks deployed the same day, the app's first deploy waiting for approval) |
| 7 | `feat/garmin-import` | Garmin `.fit` import (its own ADR), read through the import worker (ADR 0059) (merged 2026-12-15, ADR 0064) |
| 8 | before friends | ADR 0025's third-party terms: Esri basemap, Nominatim, aisstream |
| 9 | `feat/buddies` | Buddy requests, dive visibility, dives done together (ADR 0057) |
| 10 | `feat/pwa` | Web app manifest, so it installs on a phone |

Frank's AWS setup (`docs/aws-setup.md`), as of 2026-12-05:

- **Done.**
  - The five policies from `infra/iam/`.
  - The user `thermocline-deployer`, with an MFA device and an access key in the CLI profile
    `thermocline-user`.
  - The role `thermocline-operator`.
  - The CLI profile `thermocline`, tested: it reaches `assumed-role/thermocline-operator`
    with MFA.
  - `thermocline.blue`, registered in Route 53 with its hosted zone (Frank, 2026-12-04).
  - Account-wide S3 Block Public Access is on (Frank, 2026-12-05).
  - The budget alert email is in `.env` as `THERMOCLINE_ALERT_EMAIL`; the cost-center code
    is `thermocline` (Frank, 2026-12-04/05).
  - **CDK bootstrap done, 2026-12-05:** `CDKToolkit-thermocline` is `CREATE_COMPLETE`,
    template version 34, assets bucket with Block Public Access, `AWS_MANAGED_KEY`; the
    operator role assumes `cdk-thermo-deploy-role`, `-lookup-role` and
    `-file-publishing-role`. The first try stopped on an AccessDenied, fixed in
    `infra/iam/bootstrap.json` (see `infra/iam/README.md` "Checks"); Frank pasted it.
  - There is no GitHub OIDC identity provider in the account yet (Frank, 2026-12-05; read
    again through the lookup role the same day), so `thermocline-governance` creates it.
  - The hosted zone's ID is in `.env` as `THERMOCLINE_HOSTED_ZONE_ID` (2026-12-05); the zone
    holds only NS and SOA.
- **Open.**
  - **Frank: detach `thermocline-bootstrap` from the role `thermocline-operator`** (IAM →
    Roles → `thermocline-operator` → Permissions → Remove). It is only needed to bootstrap.

How Claude reaches AWS: the profile `thermocline` assumes the operator role with MFA, which
Claude can't type. Frank runs `aws sts get-caller-identity --profile thermocline` in his own
Terminal (a 1-hour session, cached by the AWS CLI); Claude then runs commands with
`eval "$(aws configure export-credentials --profile thermocline --format env)"`, never
printing the credentials or the account number. CDK CLI `npx -y aws-cdk@2.1149.0`
(latest on 2026-12-05; aws-cdk-lib 2.278.0), run from `infra/`. What the operator role can't
read itself (AWS's public AMI parameters, Route 53 zones, availability zones) Claude reads as
`cdk-thermo-lookup-role-<account>-us-east-1` (AWS's `ReadOnlyAccess`), assumed from the
operator session.

Notes for `feat/infra`. The planning notes of 2026-12-04/05 (no Lambda constructs, pinned
AMI, retained instance, no lookups, systemd with `docker run`, scripts in the image, the
pre-deploy copy for a rollback after a migration, no stack tags) are built and recorded in
ADR 0060. Still open:

- Moving Frank's database to the server: `deploy/restore.sh` and one new statement in
  `operator.json` (put under `restore/` in the app stack's bucket), on `feat/restore`
  (ADR 0060; the steps are `docs/aws-setup.md` 10). Disaster recovery uses the same script.
  The operator role still has no `ssm:SendCommand` and reads nothing in S3.
- Frank's passkey is tied to `localhost`. On `thermocline.blue` he signs in through a
  recovery link: `flask users recover 1`, run on the server.
- The GHCR package must be made public once, after the first push (`docs/aws-setup.md` 9).
- The lookup role has AWS's `ReadOnlyAccess`, which reads more than thermocline (S3 objects
  account-wide, reef-sfm included). The app does no lookups, so `operator.json` could assume
  only the deploy and file-publishing roles; `cdk diff` would then fall back to the deploy
  role. Frank's call.
- A rollback after the instance exists leaves its 16 GiB root volume (kept on termination, by
  design); Frank deletes it in the console (EC2 → Volumes, tagged `Project=thermocline`).
- `actionlint` hasn't been run on the workflow (the session's tool permissions refused it);
  `tests/test_workflow.py` checks the gates, and GitHub parses the file on push.
- Linux checks on the Mac: `docker build --target libdc -t thermocline-libdc:test .`, plus
  uv from `ghcr.io/astral-sh/uv:0.13.12`, then run pytest on a copy of the tree. That is
  how ADR 0059 was checked on arm64.

## Follow-ups (not started)

- On the server, files the app makes in `/var/lib/thermocline` carry the image user's group
  (it shows as `systemd-oom` on the host), while `first-boot.sh` and `restore.sh` set group
  10001. Nothing depends on the group (the database is mode 600, owner 10001); give the
  image's user a group with ID 10001 when the Dockerfile next changes.
- Before friends join (ADR 0055 left these for later):
  - Live ships: one watch area for the whole app (the last map moved sets it); ADR 0055 makes
    each person's area a filter on the one aisstream connection (ADR 0013 to be revised).
  - Settings hold only units; ADR 0055 also moves the map's home view to the account.
  - Suggesting an edit to a shared site, and an admin tool for merging duplicates.
  - The map shows your sites; other people's shared sites are found through search and the
    pickers, with no layer of their own yet.

- Garmin `.fit` import (ADR 0064) is proven on 13 dives of one
  Descent Mk2i. Still untried: another model, several gases, deco, a tank transmitter, CCR,
  freediving.
- Manual dive entry (dives without a computer) was promised at planning; not built.
- Candidate overlays: NCEI seafloor relief (US coasts, ~0.45 s/tile) and the Allen Coral
  Atlas benthic classes (ADR 0027, 0028). Reef-zone fills show faint seams at tile joins.
- Live ships stay on aisstream (Frank, 2026-11-30: a nice extra, unrelated to diving);
  MarineTraffic/Kpler was ruled out (sales-only enterprise API).
- Merging dives: on 20 June 2025 the Peregrine logged #29–#32 as four dives that Subsurface
  holds merged into one; thermocline keeps the computer's four (ADR 0023 evidence).
- `GET /api/conditions` is not used by the map (no "conditions now" card); the time bar
  stops at the latest day although Copernicus publishes a forecast.
- "+ Add a site" over open water prefills the nearest Nominatim label, often just the
  country ("United States"); the name is easy to type over.
- Overpass: one hard-coded endpoint, no retry or mirror.
- Thermocline cannot import its own Subsurface export; restores come from backups.
- `ruff format --check` reports files written before 2026-11-30 (new files are formatted);
  "ruff" in the suite means `ruff check`.
- ADRs 0014–0018 are accepted but still describe states that later work resolved.
- Chlorophyll legend is log-scaled in the colour ramp but the contract has no
  `legend.scale`; Copernicus layers have no legend (`legend_url` proposal in ocean notes).
- Dive currents come from the Copernicus model from June 2022 with a login (ADR 0048); before
  that, or without one, from altimetry (null before 2017-02).
- Dive outlook (ADR 0050): the thresholds (`THRESHOLDS` in `outlook/levels.py`) are starting
  values for Frank to tune after a trip; three days (`HORIZON_DAYS`, Frank's choice).
  Follow-ups: a site × day grid for planned trips (trips have no dates of their own), tides,
  thunderstorms, visibility and gusts (GFS has none); the current's model cell can fall across
  a narrow island (pick it on the site's open side); the Great Lakes count as inland; nautical
  time is an hour off Bonaire's clock (UTC−4).
- Combined dives (ADRs 0051, 0053): a combined dive takes more logs from the hint or the batch
  bar, but there is no taking one log out (split, then combine again); the gap stays under
  10 min (Frank, 2026-12-03), so Lake Allure's class surfacings (16 and 19 min) stay separate
  dives; another page can still move one part (the trip or course picker, Change site), and the combined view then names the rule
  it breaks; the trip and course pickers list each part on its own line.
- Dives entered by hand (ADR 0052): nothing notices one the computer also recorded (it shows
  twice after the next import; delete the manual copy); the form takes one gas; SQLite reuses
  the highest dive id after that dive is deleted.
- `dive.trip_id` has two writers (`PATCH /api/dives/<id>` and the trips API); fine today.
- `NETWORK_ENABLED` defaults differ per package when the key is missing (always set by
  `create_app`, so no effect).
- Subsurface XML migration: the 2026 `.ssrf` export holds only Peregrine-era dives
  (63, one site with GPS), so it would bring trips and site names, not older history.
- Photos table exists; no UI yet.
- Dive titles and courses are not in the Subsurface export (no field for them); site area and
  country are not either (Subsurface's site taxonomy mapping is unverified, ADR 0033).
- The top bar keeps its five links by Frank's choice; Courses, Sites and Data are logbook tabs
  (ADR 0034).
- In a worktree the libdc-marked tests skip (21) unless `THERMOCLINE_LIBDC` points at the main
  checkout's `vendor/libdc-install/lib/libdivecomputer.dylib` (`vendor/` is gitignored).
- Batch edit cannot clear a field on several dives (blank means keep, ADR 0029), and covers
  neither the journal, rating, visibility nor pressures. Add to trip and Add to course only add:
  taking dives off a trip or out of a course is done on its page.
- On the Ocean basemap, inland US areas (e.g. Lake Allure, Quarryville PA) draw pale and
  low-detail: Esri serves real tiles there, so the World Topo fill (ADR 0026) never shows. The
  Streets basemap (ADR 0035) is the way round it on the map and Inbox; the logbook mini map
  still uses Ocean. Ocean does not hand off to OSM past z13: Frank, 2026-12-01, no further
  action (ADR 0035, alternatives).
- Offshore (Key Largo reefs) Esri has no imagery finer than about z16 in either release, so
  Satellite is pixelated past map zoom ~16 there (ADR 0038).
- Overpass (overpass-api.de) is often "at capacity" (HTTP 502); a fetch reports OpenStreetMap
  as not answering and the other sources still land. Pressing the button again later works.
- TheDiveAPI's free plan stops at 20 requests a day (a press uses 1 to 5); PRO is $5 a month
  for 2,000 a day (ADR 0041). Its sites carry no depth and come as `divespot`.
- World Dive Centres' free plan is 20 requests a month and every press uses one; when they run
  out, shops stop arriving until the month resets (PRO $5 a month, ADR 0043).
- Timely ocean layers (Frank, 2026-12-01: "wind, currents, and sea temps with a focus on as
  much timelyness as possible"): wind (ADR 0044, 3-hourly) and the Copernicus layers (login
  in `.env` as `COPERNICUSMARINE_SERVICE_USERNAME`/`_PASSWORD`, ADR 0045) are done. The
  Copernicus model's sea temperature, current rasters and current particles show the current
  UTC hour (ADR 0047), the temperature coloured over 68–90 °F (ADR 0049). MUR stays as the
  observed sea temperature, about 2 days behind.

## Next

0. **First deploy (stream 6).** Each step outside the repo waits for Frank's word; commits,
   merges and pushes wait for his `APPROVED:`.
   - **Done 2026-12-05:**
     - `feat/infra` and `test/iam-simulation` merged and pushed; Frank pasted the new
       `cfn-exec.json` and detached `thermocline-bootstrap`.
     - **Both stacks are deployed** (`thermocline-governance`, `thermocline-app`): the
       instance runs in us-east-1a with Docker and swap, its SSM agent online;
       `thermocline.blue` and `www` resolve to its Elastic IP; the budget and the anomaly
       monitor exist. What the deploy found is in ADR 0060's Evidence; the fixes are on
       `fix/infra-first-deploy`.
     - The app's four secrets are in `/thermocline/app/` (SecureString), loaded from `.env`.
     - GitHub: `production` (Frank as required reviewer, `main` only) holds
       `AWS_DEPLOY_ROLE_ARN`; the image package is public. The deploy role trusts GitHub's
       immutable subject for this repo (ADR 0060); the first approved deploy job was refused
       at AWS sign-in until it did.
     - **The app is deployed and `https://thermocline.blue` answers** (the job for
       `aae52cf`, approved by Frank; ADR 0060's Evidence). A second deploy of the same image
       backed its empty database up to the bucket first.
     - `fix/infra-first-deploy`, `fix/github-oidc-subject` and `feat/restore` are merged;
       `cdk diff` from `main` showed no differences after the first two (the third changes
       no stack). The policy simulation was run again for the changed `operator.json`,
       which Frank pasted into IAM.
     - **Frank's log is on the server** (`docs/aws-setup.md` 10, run by Claude on his word):
       78 dives, 48 sites, account 1. `restore.sh` backed up the empty database first.
       **From here the server's database is the one that counts**; the Mac's is a copy from
       2026-12-05 for development. Frank signed in on `thermocline.blue` through a recovery
       link and has a passkey there.
     - **A review of security, cost and secrets** (ADR 0061), done on 2026-12-05.
       - Outside AWS: no secret in the repo's history, the image or (after one log was
         deleted) the CI logs. On GitHub: Dependabot alerts and security updates on, a
         ruleset on `main`.
       - In AWS: sign-in, the live policies, the server, the bucket and the domain are as
         intended, with what ADR 0061 lists as open.
       - Merged from `fix/hardening`: the account number masked in CI, weekly host updates,
         an uptime check, dropped container privileges, four response headers, CAA/SPF/DMARC
         records (live since `cdk deploy thermocline-app` that evening), budget alerts at
         85/100% and forecast (live since 2026-12-06, below).
   - **Done 2026-12-06** (ADR 0061's Evidence has the readings):
     - `cdk deploy thermocline-governance` from `main`: the budget is replaced and its
       alerts are live (85% and 100% of actual spend, 100% of forecast).
     - The update timer's first run found nothing to update, so it did not reboot. The
       first reboot was done by hand on Frank's word and watched: the site was away for
       20 s, and Docker, the app, Caddy and both timers came back by themselves.
     - Read on the server: the timers are installed and the containers run with their
       capabilities dropped.
     - Frank approved the two waiting deploy jobs (`46ade20`, `8bf22ed`); both succeeded.
     - Dependabot's pull request #1 (`uv_build` 0.13, the series the Dockerfile's `uv` is
       in) is merged on his `APPROVED:`.
     - The deploys of `dc8fd48` (the first image built with `uv_build` 0.13) and of
       `d0768ac` succeeded too.
     - The public front page (`feat/front-page`, ADR 0062).
   - **Next:**
     1. The front page is live (`05fc536`, deployed 2026-12-06), and so is
        `feat/thermocline-chart` (`706a974`, deployed 2026-12-07): open a few dives on `thermocline.blue`, among
        them the cold one that has a thermocline.
     2. **The uptime workflow** (ADR 0061 "Still open", the one thing that keeps it
        `proposed`). GitHub started three scheduled runs in the first 23 hours, six to nine
        hours apart. Frank, 2026-12-06: that is fine, "but an email would be nice". Still to
        settle with him: nobody has seen the failure mail arrive, so prove it with one run
        made to fail on purpose (or add the Route 53 health check); then finalise the ADR.
     3. Frank's, in the console: the domain's transfer lock; **a CloudTrail trail,** which
        he decided on 2026-12-06 to turn on (ADR 0061 "Left to Frank" says why it is his to
        create: management events only, a new bucket under the name the console suggests,
        SSE-KMS off). He does not remember whether he made it: read it back through the
        lookup role with an operator session (logging, every Region, the bucket closed to
        the public, the first files arrived).
     4. Cost allocation tags and budgets across projects now belong to the `aws-billing`
        repo and its role (`~/code/CLAUDE.md` "Shared AWS account: billing"), which
        activated `Environment` and `CostCenter` on 2026-12-06. Nothing to do here.
     5. Later: let the uptime check see the age of the newest backup; a full
        Content-Security-Policy; the budget against January 2027's bill; on the front page,
        a link back from the sign-in page and a wider picture for link previews; on a dive's
        page, a "Water temp" range without the first, air-warmed reading (ADR 0063); a top
        bar that fits a phone's screen.
1. Frank places sites from `/inbox` for the 17 dives still without one, or selects a day's
   dives in the logbook and uses Change site; on `/sites`, **Fill in missing areas**, then
   name the offshore Key Largo reefs' area once; then `flask capture-conditions --missing`
   for the newly placed dives. Where a site name isn't found, **Find dive spots here** in the
   Inbox fetches the view (ADR 0041).
   - `capture-conditions --missing` ran on 2026-12-01 for the 61 dives with a site (backup
     first: `instance/backups/thermocline-20261201-183357-manual.sqlite3`): 61 captured,
     0 failed. The 51 ocean dives have all ten values, currents from the hourly Copernicus
     model (ADR 0048). The 10 inland freshwater dives (Lake Allure, Homestead Crater, Blue
     Grotto, Devil's Den) have no sea temperature, current, heat stress or bleaching.
2. Frank downloads a backup from **Logbook → Data** after a curation session and keeps it off
   this Mac. Optional: `THERMOCLINE_BACKUP_DIR` in `.env` pointing at another disk.
3. Frank tunes the dive outlook's thresholds after a trip (ADR 0050); the next candidate is a
   site × day outlook for planned trips.
