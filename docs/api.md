# API contracts

The single authority for HTTP routes, JSON shapes, and CLI commands. Each route is owned
by one feature package (the **Owner** column); other packages call it but never define it.
Storage units are SI (see the header of `src/thermocline/schema.sql`); every JSON field
here uses the same SI names (`depth_m`, `temp_c`, ...). One exception: AIS speeds are `sog_kn` (knots, as AIS reports them; ADR 0004). Display conversion happens only in
the browser, in `static/js/units.js`.

Errors are JSON: `{"error": "<message>"}` with a 4xx/5xx status. Any route that needs the
network returns `503 {"error": "network disabled"}` when `NETWORK_ENABLED` is false.

**Every route needs a signed-in account** (ADR 0055) except `GET /healthz`, `GET /favicon.ico`,
`/static/`, the front page `GET /welcome` and the sign-in and link routes and pages below
(`PUBLIC_ENDPOINTS` in `src/thermocline/auth/__init__.py`). Without one: `401 {"error": "sign in
first"}` under `/api/`; a page request (GET) goes to `/signin?next=<path>` and back after signing
in, except the home address with no query, which goes to `/welcome` (ADR 0062); any other request
gets a short 401 page. Unknown paths answer the same way. **A state-changing request
(POST, PUT, PATCH, DELETE) from another site is refused** with 403: `Sec-Fetch-Site` other than
`same-origin`, or else an `Origin` whose host is not the request's (ADR 0056). Every route shows and changes only the signed-in account's
own rows. **Every response** (pages, JSON, static files, errors) carries the headers in
`BROWSER_HEADERS` (`src/thermocline/__init__.py`, ADR 0061): no content-type sniffing, no
framing by any site, and only the origin as referrer to other sites; a route that sets one
of them itself keeps its own value. Sites are a shared catalog: a shared site is everyone's to find and dive, a private
one only its creator's. Another account's dive, trip, course, combination or private site
answers exactly as a missing one does (404, never 403); in a request body, its ids are
"unknown" like ids that do not exist. `tests/test_isolation.py` checks every route.

## Accounts — owner `thermocline.auth`

| Route / command / setting | Shape |
|---|---|
| `GET /signin` | Public. "Sign in with a passkey", one button and no username (template `auth/signin.html`, `static/js/auth/pages.js`); on Windows Firefox it suggests Edge or Chrome. Afterwards it goes to `next` when that is a path on this site, else `/`. Signed in already → `/`. `Cache-Control: no-store`, as on every page here. |
| `GET /invite` / `GET /recover` | Public. Open an invitation (your name, then "Create my passkey"; the page says the operator can read the database, ADR 0055) or a recovery link ("Add the passkey"). The token is read from after `#` in the browser and posted to `/api/auth/link/...`; then `/`. |
| `GET /account` | Your account (template `auth/account.html`, linked by your name in the top bar): your passkeys with when each was added and last used, a "synced" mark, Rename, Remove (never the last), **Add a passkey**, and **Sign out**. |
| `POST /api/auth/signin/options` | Public, rate-limited. → `{challenge_id, options}`: WebAuthn request options (PublicKeyCredentialRequestOptionsJSON) for a discoverable passkey, no `allowCredentials`, `userVerification: "required"`. The challenge is single-use and lasts `CHALLENGE_S` (300 s). |
| `POST /api/auth/signin/verify` | Public, rate-limited. body `{challenge_id, credential}` (AuthenticationResponseJSON) → `{account: {id, name}}` and a new session cookie; `401 {"error"}` for anything that does not check out (unknown passkey, disabled account, wrong origin or RP ID, no user verification, used or expired challenge), each recorded as `signin_failed`. |
| `POST /api/auth/link/options` | Public, rate-limited. body `{token, name}` (an invitation needs `name`, 1–60 characters; a recovery link names its account) → `{challenge_id, options, kind: "invite"|"recovery", name}`: WebAuthn creation options (PublicKeyCredentialCreationOptionsJSON), `residentKey` and `userVerification` required, a recovery excluding the account's passkeys. An unknown, used or expired link, or a recovery link for a disabled account, all answer `404 {"error"}` alike. |
| `POST /api/auth/link/verify` | Public, rate-limited. body `{token, challenge_id, credential, name?}` (RegistrationResponseJSON; `name` names the passkey) → `201 {account: {id, name}}` and a session cookie. An invitation makes the account (not an admin); a recovery link adds the passkey to its account. The link is then used. `400` when the passkey does not check out. |
| `POST /api/auth/signout` | Ends this session (deletes its row) and clears the cookie → 204. |
| `GET /api/account` | → `{id, name, is_admin, passkeys: [{id, name, created_at, last_used_at, backed_up, transports}]}` |
| `POST /api/account/passkeys/options` / `.../verify` | Add a passkey to your account: options exclude the ones you have; verify body `{challenge_id, credential, name?}` → `201` passkey. |
| `PATCH /api/account/passkeys/<id>` | body `{name}` → passkey. Someone else's: 404. |
| `DELETE /api/account/passkeys/<id>` | → 204; the sessions that passkey started end. Your last passkey → `409`. Someone else's: 404. |
| Sessions | The cookie `__Host-thermocline` (Secure, HttpOnly, SameSite=Lax, Path=/) over HTTPS, `thermocline_session` on http://localhost, holds a random 256-bit token; the server keeps only its SHA-256 (`session`). 30 days (`SESSION_DAYS`) at most, a new one at each sign-in. |
| Rate limit | `AUTH_RATE_LIMIT` (20 per 5 minutes) per address on the four public routes above → `429` with `Retry-After`. Behind the proxy the address comes from `X-Forwarded-For` (`THERMOCLINE_TRUST_PROXY=1`). |
| `THERMOCLINE_ORIGIN` | Where the app is served: `https://thermocline.blue` in production; `http://localhost:<DEFAULT_PORT>` by default. The WebAuthn origin and RP ID, the links and the cookie follow from it (`auth/config.py`). An IP address is refused (passkeys need a name). |
| `flask users invite EMAIL` | Prints a single-use invitation link, valid 7 days (`INVITE_DAYS`): `<ORIGIN>/invite#<token>`. The token is after `#`, so it never reaches a server log; only its hash is stored. Nothing is mailed: send the link yourself. |
| `flask users recover ID` | The same for a recovery link (`<ORIGIN>/recover#<token>`) that adds a passkey to an enabled account. |
| `flask users disable ID` / `enable ID` | A disabled account cannot sign in, and its sessions end at once. |
| Audit | `auth_event`: `signin`, `signin_failed`, `signout`, `passkey_added`, `passkey_removed`, `invite_created`, `invite_used`, `recovery_created`, `recovery_used`, `account_disabled`, `account_enabled`, with the address (or `cli`). |
| `THERMOCLINE_LOCAL_ACCOUNT=<id>` | Development only: the app acts as that account for a request from this machine (`127.0.0.1`, `::1`) carrying no proxy header (`X-Forwarded-For`, `X-Forwarded-Host`, `Forwarded`, `X-Real-IP`), if it exists and is not disabled, when no session cookie names an account (ADR 0058). Not a number → the app does not start. Never set on a server. |
| `flask users create NAME [--admin]` | Creates an account; prints `created account <id>: NAME`. |
| `flask users list` | One line per account: id, name, `(admin, disabled)` as they apply. |
| `flask users rename ID NAME` | Renames an account; exit 1 if there is none. |
| `--user ID` on `import-shearwater` and `export-subsurface` | Whose log the command uses. Without it: the local account, else the only account; with several and no local account it stops and asks for `--user`. |

## Buddies — owner `thermocline.buddies`

What one account may see of another's is decided in `buddies/access.py` alone (ADRs 0057, 0065).
Someone who isn't a buddy, a dive that isn't shared and an id that doesn't exist all answer the
same 404.

| Route | Shape |
|---|---|
| `GET /buddies` | Page (a logbook tab, marked while someone waits for your answer): requests, your buddies, everyone else with an account, and what you share. |
| `GET /buddies/<user_id>` | Page: the trips and dives a buddy shares with you, newest first. |
| `GET /buddies/<user_id>/trips/<trip_id>` | Page: one of those trips, with its shared dives only (the dates and count come from them), and the journal if its owner shares it. A trip with no shared dive → 404 (ADR 0067). |
| `GET /buddies/<user_id>/dives/<dive_id>` | Page: one of them, read-only: site, date and time, depths, duration, temperatures, profile, conditions, title, number, rating, and the journal if its owner shares it. A private site is named only as one. |
| `GET /api/buddies` | → `[{id, name, state}]`, every other enabled account by name. `state`: `buddies`; `asked` (you asked and wait; also after a refusal, which you aren't told of); `asking` (they asked you); or null. |
| `POST /api/buddies` | body `{user_id}` → `{id, state}`; 201 for a new request. If they had asked you, you are buddies. Yourself → 400; no such account → 404. |
| `POST /api/buddies/<user_id>/accept` / `.../decline` | Answers their request → `{id, state}`; 404 when none waits. |
| `DELETE /api/buddies/<user_id>` | Ends the connection, or takes back your request → 204. Each other's dives are hidden at once. |
| `GET /api/dives/<id>/together` | One of your dives → `[{user_id, name, dive_id, state, href}]` (ADR 0066). `state`: `together` (you both said so; `dive_id` and `href` null once their dive isn't shown to you); `asking` (they said so); `suggested` (the dives match); `asked` (you said so and wait). |
| `POST /api/dives/<id>/together` | body `{dive_id, together}`: whether your dive was done with that one of a buddy's → the same list. Only a `dive_id` the list offers; any other → 404. |
| `GET /api/sharing` / `PUT /api/sharing` | `{new_dives: "buddies"|"private"}`: who sees a dive you enter or import, and a trip you make (default `buddies`). |
| `POST /api/sharing/all-dives` | body `{audience: "buddies"|"private"}` → `{updated}`: all your dives at once. |

## App — owner the app factory (`create_app` in `src/thermocline/__init__.py`)

| Route | Shape |
|---|---|
| `GET /healthz` | `{"ok": true}` (`scripts/serve.sh` waits for it). |
| `GET /favicon.ico` | The browser icon as a 32 px PNG (`image/png`, cached for `FAVICON_MAX_AGE_S`), for browsers that ask on their own. Every page (`templates/base.html`) also links the SVG `static/icons/thermocline.svg`, the artwork the PNGs are rendered from, and `static/icons/apple-touch-icon.png` (180 px, for a phone's home screen). |

## Import — owner `thermocline.importers`

| Route / command | Shape |
|---|---|
| `flask import-dives PATH... [--user ID]` | Imports files into one account's log: Shearwater Cloud database exports, Garmin `.fit` dives, `.zip` files of those (ADR 0064). Prints `added N, already had M`; a file that can't be imported is named, the others still go in, and the exit status is 1. Re-running on the same or a newer file never duplicates and never overwrites user-edited logbook fields; the same file imported by another account becomes that account's own dives. |
| `flask import-shearwater PATH [--user ID]` | The same, for one file. |
| `GET /import` | Upload page (template `importers/import.html`). |
| `POST /import` (multipart field `file`, repeated for several files) | Same import as the CLI, into the signed-in account's log. Redirects to `/inbox` when any new dive lacks a site, else to `/`. When some files, or some `.fit` files in a `.zip`, were not imported but others were (or were already in the log): `200`, the import page saying what was added and what was not. The import page with a message, and nothing imported: `400` no dive that can be imported; `413` over `MAX_CONTENT_LENGTH`; `422` the file could not be read (the worker crashed, timed out, or answered too much or nonsense); `503` libdivecomputer missing, or a Linux server that can't lock the worker down. |

Each file is read by a separate, locked-down worker process, `thermocline.importers.worker`
(ADR 0059; what it is given and may do: `importers/sandbox.py`). The CLI reports the same
failures as the page. Config keys, defaults in `sandbox.DEFAULTS` and `importers/cli.py`:
`IMPORT_TIMEOUT_S` (wall clock), `IMPORT_CPU_S`, `IMPORT_MEMORY_MB` (Linux),
`IMPORT_OUTPUT_MB` (the most of the worker's answer read), `MAX_CONTENT_LENGTH` (128 MB
unless set). `IMPORT_WORKER_COMMAND` replaces the worker program, for tests only.

## Backups — owner `thermocline.backup`

| Command / trigger | Behaviour |
|---|---|
| `flask backup [--dest DIR]` | Backs up now to `BACKUP_DIR` (or `DIR`). Prints `backed up to <path>`; exit 1 if the copy fails verification. |
| automatic | Once a day while the app serves requests (a request looks at most hourly); off when `TESTING`. Failures are logged, never shown as an error page. |
| before every import | `flask import-shearwater` and `POST /import` back up first (label `pre-import`); a failed backup is logged and the import still runs. |
| `GET /data` | "Your data" page (template `backup/data.html`, a logbook tab): the account's totals, the download below and the Subsurface export. An admin also sees the whole-database backups in `BACKUP_DIR` newest first, its size, and the database path to restore over. |
| `GET /data/thermocline.sqlite3` | "My data" (ADR 0055): the signed-in account's own rows (its site notes and passkeys included; no sessions, links, challenges or audit events), its sites (added, dived or noted; `created_by` blank on a shared site someone else added) and the points of interest they link to, as a download named `thermocline-<YYYYmmdd-HHMMSS>-export.sqlite3` (`application/vnd.sqlite3`, `Cache-Control: no-store`). Made from a verified backup in a temporary folder, never in `BACKUP_DIR` (ADR 0034), with every other account's rows removed, rebuilt (VACUUM) so nothing removed lingers, and checked again. A copy that fails → `500` text, no file. |

Files are `thermocline-<YYYYmmdd-HHMMSS>-<manual|auto|pre-import|export>.sqlite3`, each a verified SQLite
copy (integrity check and per-table row counts); the newest `BACKUP_KEEP` (14) are kept.
`BACKUP_DIR` is a `backups` folder next to the database unless `THERMOCLINE_BACKUP_DIR` is set.
To restore, stop the app and copy a backup over `instance/thermocline.sqlite3` (whole-database
backups only; a "my data" file holds one account's rows). On the server, `deploy/restore.sh`
does it, after `check_restorable` (`backup/core.py`) says the app could start on the file.

## Dives, sites, settings — owner `thermocline.api`

| Route | Request → Response |
|---|---|
| `GET /api/dives` | → `[DiveSummary]`, newest first. Query `?site_id=` filters. |
| `GET /api/dives/inbox` | → `[DiveSummary]` with `site_id` null, oldest first. |
| `GET /api/dives/<id>` | → `Dive` (all `dive` columns + `site` object or null + `gases` list + `manual`, true for a dive entered by hand, ADR 0052). |
| `GET /api/dives/<id>/samples` | → `[{t_s, depth_m, temp_c, pressure_bar, ppo2, cns, ndl_s, deco_stop_m, tts_s}]` |
| `POST /api/dives` | A dive entered by hand (ADR 0052). body: `start_local` (local date and time, `YYYY-MM-DDTHH:MM[:SS]`, no offset; stored with seconds), `duration_s` (whole seconds > 0) and `max_depth_m` (> 0), all required; optional `avg_depth_m` (≤ `max_depth_m`), `min_temp_c` ≤ `max_temp_c`, `dive_mode` (a value of `DIVEMODES` in `libdc.py`, or null), `gases` (`[{"o2", "he"?}]`, fractions, o2 + he ≤ 1), `dive_number` (> 0 or null), `site_id` (null: the Inbox) and any `PATCH` field → `Dive` (201, `Location` header). `fingerprint` is `manual:<uuid4>`; `computer_*` and `import_source_id` are null. Bad or unknown fields → 400 and nothing is written. |
| `PATCH /api/dives/<id>` | body: any of the user-editable columns (`title, buddy, divemaster, rating, visibility_m, weight_kg, suit, tank, start_pressure_bar, end_pressure_bar, entry, tags, journal, trip_id, audience, notes_shared`; `audience` is `private` or `buddies`, `notes_shared` a boolean, ADR 0057) → `Dive`. On a dive entered by hand also the core fields `start_local, duration_s, max_depth_m, avg_depth_m, min_temp_c, max_temp_c, dive_mode, gases, dive_number`, under the `POST` rules (checked against the stored values); on a computer dive they are a 400 saying the computer recorded them. Changing a manual dive's `start_local` deletes its conditions snapshot (ADR 0052). Unknown keys → 400. Sets `updated_at`. |
| `DELETE /api/dives/<id>` | → 204 for a dive entered by hand; its samples, raw log, conditions snapshot, course membership and photo rows go with it (`ON DELETE CASCADE`), its site, trip and course stay. A computer dive → `409` (the next import would bring it back); a row that refers to the dive without a cascade → `409`, nothing deleted (ADR 0052). |
| `POST /api/dives/<id>/site` | body `{"site_id": N}` (a site you can see, else 404) **or** `{"new_site": {name, lat, lon, kind?, poi_id?, area?, country?, visibility?}, "force": false}` → `Dive`. A new site within 150 m of an existing one returns `409 {"error": "nearby", "nearby": [Site + distance_m]}` unless `force` is true. Moving a dive to a different site deletes its conditions snapshot (ADR 0021). |
| `POST /api/dives/site-bulk` | body `{"dive_ids": [..], "site_id": N}` → `{"updated": n}`. Moving a dive to a different site deletes its conditions snapshot (ADR 0021). |
| `POST /api/dives/edit-bulk` | body `{"dive_ids": [..], "changes": {buddy?, divemaster?, suit?, tank?, entry?, weight_kg?, audience?, add_tags?}}` → `{"updated": n}`. Sets each given field on every listed dive (validated like `PATCH`); `add_tags` is added to each dive's tags. Unknown keys → 400; unknown dive ids → `400 {"error", "missing": [..]}` and nothing changes (ADR 0029). |
| `GET /api/sites` | → `[Site]`: the catalog you can see (every shared site and your private ones), for search, pickers and forms. |
| `GET /api/sites.geojson` | → FeatureCollection of **your** sites (added, dived or noted by you); properties `{id, name, kind, wishlist, dive_count, last_dived}` over your dives (`dive_count` counts a combined dive's logs once, ADR 0051; `last_dived` = latest `start_local` or null; `wishlist` yours). |
| `POST /api/sites` | body `{name, lat, lon, kind?, wishlist?, poi_id?, notes?, area?, country?, visibility?}` → `Site` (201): added by you, `shared` unless `visibility` is `private`; `wishlist` and `notes` become your note. An `area` or `country` left out is filled: from the nearest site within 15 km that has an area (`AREA_NEAR_M` in `api/areas.py`), else from Nominatim (municipality, city, town, island, village; never county or state; country in English), else `""`. The same applies to a `new_site` (ADR 0033). |
| `PATCH /api/sites/<id>` | → `Site`. `wishlist` and `notes` are your own note, on any site you can see (an emptied note is removed). Its name, position, kind, area, country and POI link: only if `editable`, else 403; `visibility`: only if `mine`, else 403, and 409 while someone else dives or notes it. All or nothing. Moving a site more than 1 km deletes every dive's conditions snapshot there (ADR 0024); moving it farther than `AREA_NEAR_M` without giving `area` or `country` fills both again, as for a new site. |
| `DELETE /api/sites/<id>` | → 204: only an `editable` site (else 403), and only while nobody else dives or notes it (else 409). Your dives there keep existing, with `site_id` null, and lose their conditions snapshots (ADR 0024). |
| `POST /api/sites/area` | body `{"site_ids": [..], "area": "Key Largo", "country"?: "United States"}` → `{"updated": n}`. Sets the area (and the country, when given) on every listed site; trimmed. Ids of sites you cannot see → `400 {"error", "missing": [..]}`; sites you cannot change → `403 {"error", "locked": [..]}`; either way nothing changes. Unknown keys → 400. |
| `POST /api/sites/fill-areas` | → `{"filled": [{id, name, area, country}], "remaining": n}`. Fills blank areas and countries of the sites you may change (yours; for an admin, shared ones too) as for a new site, oldest site first, so a filled site lends its area to the next; never overwrites. Nominatim is asked at most once per site (1 req/s). |
| `GET /api/sites/nearby?lat=&lon=&radius_m=500` | → `[Site + distance_m]` nearest first, among the sites you can see. Only those lend a new site their area. |
| `GET /api/suggest-view?dive_id=N` | → `{lat, lon, zoom, reason}`: where the site picker should open. Reason is one of `gps` (the dive has no site and its computer had a GPS fix), `trip` (a dive within 3 days either side already has a site), `last_site`, `world`. |
| `GET /api/geocode?q=` | → `[{name, lat, lon, bbox}]` (`bbox` = `[w, s, e, n]`, `name` = full display name) place search (Nominatim, server-side, 1 req/s, identifying User-Agent). |
| `GET /api/reverse?lat=&lon=` | → `{name}` short place label for a dropped pin. |
| `GET /api/settings` / `PUT /api/settings` | → `{units: "imperial"|"metric"}`, the signed-in account's own (default imperial). |

`DiveSummary` = `{id, dive_number, start_local, duration_s, max_depth_m, min_temp_c, site_id, site_name, lat, lon}`.
`Site` = the `site` columns except `created_by` (who added a site is never shown), plus your own
`wishlist` (0/1) and `notes` from `site_note`, `mine` (you added it) and `editable` (you added it,
or it is shared and you are an admin; ADR 0055).

## Pages — owner `thermocline.web`

`GET /welcome` the front page, public (ADR 0062; template `web/welcome.html`, stylesheet
`static/css/welcome.css`): what Thermocline is, in words and drawings of invented dives. The same
for everyone, it reads nothing stored, runs no script and loads nothing from another site; it
links `/signin` (or `/`, as "Open your map", when signed in) and the code (`SOURCE_URL` in
`src/thermocline/web/__init__.py`). Not signed in, `GET /` with no query leads here.
`GET /` map (the home screen; its site panel edits, moves and deletes a site you may change, or
keeps your note on a shared one someone else added, and "+ Add a site" drops a new one, shared
unless "Keep it private" is ticked, ADR 0055; a "Reefs" group toggles Allen Coral Atlas reef zones, ADR 0028; the Places
group has **Find dive spots here**, and a pill at the top right shows whether ship tracking
works, ADR 0042, beside a "Windy ↗" link that opens windy.com at the same place with the matching
layer, ADR 0044; each Layers section collapses from its heading, remembered per browser),
`GET /inbox`
site inbox and picker (reef zones always on). Deep link:
`/?site=<id>&lat=<lat>&lon=<lon>` flies to the site (zoom 12) and opens its panel (used by the logbook sheet).
`/inbox?dive=<id>` opens the picker on that dive and that day's other dives at the same site
(or that day's unplaced dives), and returns to `/dives/<id>` once they are all placed (used by the
sheet's Change site / Place this dive and the logbook's "needs a site").
`/inbox?dives=<id>,<id>` opens the picker on exactly those dives, all selected, and returns to
`/logbook` once they are placed (the logbook's batch Change site). In every mode the picker lists
existing sites to use, ranked: used by another dive that same day, within the trip window
(3 days), most recently dived, then the rest (`siteSuggestions` in `static/js/map/placing.js`).
GPS coordinates typed in the picker's search box (decimal degrees, degrees and minutes, or
degrees, minutes and seconds) drop a new-site pin at exactly that point and are never sent to
place search (`parseCoordinates` in `static/js/map/search.js`, ADR 0040).

## Ocean layers and conditions — owner `thermocline.ocean`

| Route / command | Shape |
|---|---|
| `GET /api/layers?date=YYYY-MM-DD` | → `[Layer]` for that date (default: latest available). A raster `Layer` = `{id, name, group, type: "raster", tiles: [url template], tileSize, minzoom, maxzoom, attribution, opacity, time: "daily"|"hourly"|null, date, valid (the hour an hourly layer shows, ISO UTC; the latest is the current hour, a past day noon, ADR 0047; else null), legend: {unit, min, max, colors: [..], quantity?} | null, default_on}`; `quantity` is `temperature` or `temperature_change` on °C legends, so the page can show °F (a change only scaled), and `current_speed` (always shown in knots, as on the dive sheet) or `wind_speed` (knots for imperial) on m/s legends. A particle `Layer` = `{id, name, group, type: "particles", field, url (its field, below), regional (asked for the area in view), water_only (kept to OpenStreetMap's water in the page, ADR 0046), speed (pixels per frame per unit), attribution, opacity, time: "3-hourly"|"hourly", date, legend, default_on}` (ADR 0044); `current_particles` is listed only when a Copernicus Marine login is set (ADR 0045). |
| `GET /api/particles/<field>?date=YYYY-MM-DD` | → `{field, time, source, units, width, height, lon0, lat0, dlon, dlat, uMin, uMax, vMin, vMax, data}`: a vector grid for the map's particles, `data` = base64 bytes (u, v interleaved, south row first, west to east, each scaled to 1–255 between its min and max; byte 0 is no data, such as land under currents). `wind`: NOAA GFS 10 m wind from PacIOOS ERDDAP at 1°, the 3-hour step at or before now, or noon UTC on a past `date`; cached per step. `currents?bbox=w,s,e,n` (required, at most 40° across, rounded out to whole degrees): Copernicus Marine surface currents (`cmems_mod_glo_phy-cur_anfc_0.083deg_PT6H-i`) at up to 1/12°, thinned to 360 cells a side, the 6-hour step at or before now or noon UTC on a past `date`; cached per step and area; 409 when no Copernicus login is set. 404 unknown field, 400 bad date or area, 503 network disabled, 502 `{error}` when the service fails (never with the password). |
| `GET /api/conditions?lat=&lon=&date=YYYY-MM-DD` | → `Conditions` computed now, not stored. |
| `POST /api/dives/<id>/conditions` | Captures and stores the snapshot for the dive's site and date → `Conditions` (201), replacing any stored snapshot (calling it is the explicit re-capture). 409 if the dive has no site. |
| `GET /api/dives/<id>/conditions` | → stored `Conditions` or 404. |
| `flask capture-conditions [--missing]` | Captures snapshots for dives that have a site but none yet, every account's (an operator command); each snapshot belongs to its dive's owner. |

`Conditions` = the `conditions_snapshot` columns, with `sources` decoded from `sources_json`. At an inland site, where neither sea-temperature product has water within reach (both answer with no value nearby, not an outage), `wave_height_m` is null and its source says so: the wave model's nearest sea cell would be far away. With a Copernicus Marine login, currents from June 2022 come from the Copernicus model at the dive's hour, with `time_used`, the cell's `lat`/`lon` and no `url` (ADR 0048); otherwise, or when it fails (listed under `tried`), from NOAA `nesdisSSH1day`.

## Points of interest — owner `thermocline.pois`

| Route / command | Shape |
|---|---|
| `GET /api/pois?bbox=w,s,e,n&kinds=wreck,divespot,dive_shop,obstruction&q=` | → FeatureCollection; properties `{id, kind, name, depth_m, description, url, source}`. At most 2000 features. `q` (optional) filters by case-insensitive name substring; with `q`, `bbox` is optional and results are capped at 20. |
| `POST /api/pois/fetch` | body `{"bbox": [w,s,e,n], "sources": ["osm","noaa","wikidata","thediveapi","divecentres"]}` → `{"fetched": {source: n}, "errors": {source: message}, "notes": {source: {...}}}` (`notes` only when a source reported something: the RapidAPI sources give `{remaining, limit, capped, period}`, their requests left, whether the area had more than one fetch brings, and `period` `day` or `month` from RapidAPI's reset header; ADRs 0042, 0043). `sources` defaults to every source whose key is set: `thediveapi` (TheDiveAPI's dive sites, ADR 0041) and `divecentres` (its World Dive Centres: dive operators as `dive_shop`, one request per fetch, ADR 0043) need `RAPIDAPI_KEY`, and asking for either without one is a 400. One failing source does not stop the others; 502 `{"error": "all sources failed", ...}` when every source fails. Upserts by `(source, source_ref)` (NOAA ENC features have no stable id: keyed by position, copies within 30 m merged). |
| `flask fetch-pois --bbox w,s,e,n [--source osm]` | Same as above from the CLI. The Inbox's **Find dive spots here** button sends the map's view (at most 4° across, ADR 0041). |

## Live ships — owner `thermocline.ais`

| Route | Shape |
|---|---|
| `GET /api/ais/status` | → `{enabled, connected, vessels, bbox, state, last_message_s, error, retry_in_s}`. `enabled` false when no `AISSTREAM_API_KEY`. `state` is `off`, `idle` (no area watched yet), `connecting`, `retrying` (an attempt failed and nothing has connected since; `error` says why, `retry_in_s` counts down the pause), `waiting` (connected, no ship message in 120 s) or `live` (`last_message_s` = seconds since the last ship message). ADR 0042. |
| `POST /api/ais/watch` | body `{"bbox": [w,s,e,n]}`: sets the area the relay subscribes to (one area at a time). → status |
| `GET /api/ais/vessels?bbox=` | → FeatureCollection; properties `{mmsi, name, sog_kn, cog_deg, heading_deg, ship_type, updated}` |
| `GET /api/ais/stream` | Server-sent events, event `vessel`, data = one Feature as above. |

The API key never leaves the server. Details: `watch` clamps the area (default 25 square
degrees) and returns the clamped bbox in the status; `watch` and `stream` return 409 when
AIS is disabled and `watch` returns 503 when the network is disabled; `stream` first sends
every vessel already known, then live updates; `updated` is an ISO 8601 UTC string. The
dev server must run threaded (Flask's default) for SSE.

## Logbook, journal, trips, courses, sites — owner `thermocline.logbook`

| Route | Shape |
|---|---|
| `GET /logbook` | Logbook list page. Each row shows its tags; clicking one shows only dives with that tag (`?tag=`, exact, any case) alongside the text filter (`?q=`, which also matches a dive's title, trip and course). Consecutive dives of one trip sit under a header row linking the trip with its dates, and within it consecutive dives of one course under an indented header linking the course ("4 of 6 dives" when other dives interrupt either, ADR 0037). Rows can be selected (shift-click for a range) for batch **Change site** (`/inbox?dives=`), **Edit details** (`POST /api/dives/edit-bulk`; the tag box offers your tags and PADI specialty dives), **Add to trip** (an existing trip or a new one, `/api/trips`; moves the dives off any other trip) and **Add to course** (an existing course or a new one, `/api/courses`). |
| `GET /dives/<id>` | The logbook sheet: an editable title, profile chart (beside it, temperature by depth on the same depth scale, with a band and a sentence for the thermocline when the dive passed through one: `static/js/logbook/thermocline.js`, ADR 0063), fields, conditions snapshot, journal, mini map; links its trip and course. Tags edit in a picker: the dive's tags, a box for a new one, your tags by use and PADI specialty dives (`SPECIALTIES` in `static/js/logbook/padi.js`, ADR 0031). Print stylesheet included. |
| `GET /dives/new` | Add a dive by hand (template `logbook/dive_new.html`, linked as **Add dive** from the logbook header): its time, bottom time, depths, water temperatures, mode, one gas and number, a site from your sites or none (the Inbox), and the logbook fields, in display units (`static/js/logbook/divefields.js`); saves with `POST /api/dives`, then opens the dive's sheet. A manual dive's sheet says "Entered by hand" under Computer and has **Edit dive** (the same core fields, `PATCH`) and **Delete dive** (asks first, then back to `/logbook`). ADR 0052. |
| `GET /trips`, `GET /trips/<id>` | Trip journal pages. |
| `GET/POST /api/trips`, `GET/PATCH/DELETE /api/trips/<id>` | `Trip` = `trip` columns + `dive_ids`. `audience` (`private` or `buddies`; a new trip's is the account's default, `GET /api/sharing`) and `notes_shared` (boolean) as on a dive (ADR 0067). |
| `GET /sites` | Your sites (added, dived or noted by you; the catalog is search and the map, ADR 0055) grouped Country → Area → Site with site and dive counts (ADR 0033). Select sites (shift-click for a range) and **Set area** (an existing area's name brings its country; `POST /api/sites/area`), or **Edit** one selected site's name, kind, area, country, notes and wishlist mark (`PATCH /api/sites/<id>`; moving a site is done on the map, ADR 0039; on a shared site someone else added only your notes and wishlist mark); click an area's name to rename it for all its sites; **Fill in missing areas** (`POST /api/sites/fill-areas`) while any site lacks one. Each site links to the map, its dive count to the logbook filter. |
| `GET /courses`, `GET /courses/<id>` | Course pages: name, agency, instructor, notes, the course's dives as cards (with titles and tags) and a picker for its dives. |
| `GET/POST /api/courses`, `GET/PATCH/DELETE /api/courses/<id>` | `Course` = `course` columns (`id, name, agency, instructor, journal, created_at`) + `dive_ids` in dive order. Create needs `name`; `agency`, `instructor`, `journal` are strings (default `""`). Writing `dive_ids` replaces the membership and moves those dives out of any other course; a dive's trip is untouched. Unknown dive ids → `400 {"error", "missing": [..]}` and nothing is written; unknown keys → 400. Delete keeps the dives (ADR 0030). |
| `GET /combinations/<id>` | A combined dive (ADR 0051): each log as a session from its computer (vendor, model, serial, start, duration, max depth, its own profile chart, the time at the surface or the overlap before it) linking its own sheet, which links back; the whole dive's numbers ("41 + 42"), time (the union of the logs' intervals), deepest and coldest; the first log's site, trip and course; a note when the logs no longer meet the rule below; **Split**. On `/logbook` a combination is one row at its first log's start, inside trip and course runs, counted once there and on the trips, courses and sites pages (one card on a trip or course page); selecting it selects every log. Three or more logs numbered one after another show as a range ("29–32", ADR 0053). The batch bar's **Combine** combines the selected rows, combined ones included, and a **Combine?** hint (confirmed before it acts) sits between consecutive rows, single dives or combinations, whose logs the API would accept together. After Combine and the other batch actions the list reloads at the same place. |
| `POST /api/combinations`, `GET/DELETE /api/combinations/<id>` | `Combination` = `combination` columns (`id, created_at`) + `dive_ids` in dive order + the whole dive's `start_local`, `duration_s` (the union), `max_depth_m`, `min_temp_c`. Create: body `{"dive_ids": [..]}` with at least two distinct dives, else 400 (unknown ids → `400 {"error", "missing": [..]}`); Whole combinations may be included: they are replaced by one combination of all the dives (ADR 0053). `409 {"error", "reason"}` when they cannot be one dive: `combined` (a combination is only partly included, with `combined: [..]` naming those dives, or the dives are already exactly one combination), `gap` (in dive order a log starts `COMBINE_GAP_S` or more after the logs before it end, `logbook/combinations.py`; overlap is fine), `site`, `trip` or `course` (all logs share each, "none" included). Delete splits it. Neither writes a log's `dive` row. |

## Export — owner `thermocline.export`

| Route / command | Shape |
|---|---|
| `GET /export/subsurface.ssrf` | The signed-in account's log as Subsurface XML (divelog version 3), as a download named `thermocline-<YYYY-MM-DD>.ssrf`. Linked from the Data page. |
| `flask export-subsurface PATH [--user ID]` | Writes one account's log the same way to `PATH`; prints `exported N dives to PATH`. |

Contents: the account's sites (added, dived or noted; gps, its own notes; kind and its wishlist mark in `description`), trip (`location` = name,
`notes` = journal) and dive (number, date/time, duration, rating, tags, buddy, divemaster, journal
as `notes`, suit, cylinders per gas with tank and start/end pressure, weight, computer model,
max/mean depth, water temperature, surface pressure, samples). Serial, visibility in metres and
entry go in `<extradata>`. Conditions snapshots and raw computer logs are not exported (ADR 0023);
neither are dive titles and courses (Subsurface has no field for them).

## Dive outlook — owner `thermocline.outlook`

| Route | Shape |
|---|---|
| `GET /api/outlook/sites/<id>` | → `Outlook`: a call per day for the site from forecast wind, waves and current judged against its exposure (ADR 0050). Kept per site and account for 3 hours (10 minutes when a source failed): the yardstick is personal. 404 unknown site (or someone else's private one), 503 network disabled. A failing source never fails the answer: it is listed in `missing`, with the reason in `sources`. |

`Outlook` = `{site_id, generated_at, exposure, days, sources, missing, yardstick}`:

- `exposure` = `{text, inland, fetch_m, bearing_step_deg, computed_at, source}` or null when it
  could not be worked out (then wind and waves count as onshore). `fetch_m` is metres of sea per
  bearing from 0° true in steps of `bearing_step_deg` (stored in `site_exposure`, worked out again
  when the site moves). An `inland` site (a spring, a quarry, or no sea within 2 km) has
  `text` "Inland water: no sea forecast applies." and no `days`, and no forecast is fetched.
- `days` = `[{date, level, label, confidence, window: {start, end}, reasons, factors}]`, up to 3
  from the site's local today, only days every answering source covers. `level` is 1–4 and
  `label` its text (`LEVELS` in `outlook/levels.py`); `confidence` is `confident` (days 1–3) or
  `less certain`; `window` is the day's 08:00–17:00 at the site in nautical time, as UTC.
- `factors` = `{wind?, waves?, current?}`, each the worst hour in the window with its `level` and
  `time`: wind `{speed_ms, from_deg, from_compass, exposure}`, waves `{height_m, period_s,
  from_deg, from_compass, exposure}`, current `{speed_ms, toward_deg}`. `exposure` is `onshore`,
  `partial`, `offshore` or `unknown`.
- `reasons` = `[{factor, level, notes}]`, worst first; `notes` are unit-free phrases
  ("onshore here", "blocked by land here", "long-period swell", "rougher than any dive you've
  logged"). The page writes each line from the factor's values (`static/js/map/outlook.js`).
- `sources` = per `wind`, `waves`, `current`: `{dataset, url, lat, lon, first, last}` (the grid
  cell that answered and the series' time span; `url` null for Copernicus) or
  `{dataset, reason, url}` (the failed query, or null); `exposure`: `{source, computed_at}` or
  `{dataset, reason}`.
- `missing` = the factors (or `exposure`) that could not be had; `current` without a Copernicus
  login.
- `yardstick` = `{wave_height_m, current_speed_ms}`: the largest in the account's own `conditions_snapshot` rows, or null.
