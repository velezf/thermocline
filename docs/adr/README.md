# Architecture Decision Records

One decision per file, numbered. An ADR states the decision, the alternatives and the
evidence. Accepted ADRs are not edited: a later ADR supersedes them, and this index marks
the old one `superseded by NNNN`. `proposed` ADRs record decisions taken in a stream that
has not merged yet; they are finalised (accepted, revised or dropped) at its merge.

| # | Decision | Status |
|---|---|---|
| [0001](0001-shearwater-cloud-db-via-libdivecomputer.md) | Import from the Shearwater Cloud database export, parsed with libdivecomputer | accepted |
| [0002](0002-flask-sqlite-maplibre.md) | Flask + SQLite + MapLibre, run locally | accepted; running locally superseded by 0054, single-user by 0055 |
| [0003](0003-feature-packages-plug-in-through-init-app.md) | Feature packages plug in through `FEATURES` and `init_app(app)`, one owner per route | accepted |
| [0004](0004-si-storage-display-conversion-in-units-js.md) | Store SI units and the computer's wall-clock time; convert for display only in `units.js` | accepted |
| [0005](0005-idempotent-import-never-overwrites-the-logbook.md) | Re-import is idempotent and never touches what Frank wrote | accepted |
| [0006](0006-sites-are-reusable-records.md) | Sites are reusable place records that dives point to; wishlist is a flag on the same record | accepted |
| [0007](0007-site-inbox-and-suggested-view.md) | Unplaced dives wait in a site inbox; the picker opens where the trip already is | accepted |
| [0008](0008-place-search-via-nominatim-server-side.md) | Place search and reverse labels via Nominatim, called only from the server | accepted |
| [0009](0009-json-errors-under-api.md) | Everything under `/api/` answers errors in JSON; pages keep HTML errors | accepted |
| [0010](0010-network-gate-and-offline-tests.md) | One network switch, injectable clients, offline tests; record what was verified live | accepted |
| [0011](0011-personal-data-stays-out-of-git.md) | Frank's dive data and secrets stay out of git; fixtures carry the minimum | accepted |
| [0012](0012-poi-sources-and-local-poi-table.md) | Points of interest from OSM, NOAA ENC Direct and Wikidata, fetched on request into a local table | accepted |
| [0013](0013-ais-server-side-relay-with-sse.md) | Live ships through a server-side aisstream.io relay, an in-memory store and SSE | accepted |
| [0014](0014-conditions-snapshot-captured-once.md) | Each dive's ocean conditions are captured once and kept fixed, with their sources | accepted |
| [0015](0015-ocean-data-sources.md) | Ocean layers from GIBS and Copernicus tiles; point values from ERDDAP; CRW alerts ported from el-nino-watch-2026 | accepted |
| [0016](0016-no-build-es-modules-pinned-cdn.md) | Plain ES modules, no build step; one pinned MapLibre version and one basemap URL, owned by `thermocline.web` | accepted |
| [0017](0017-esri-world-ocean-base-basemap.md) | Esri World Ocean Base is the default basemap; satellite and GEBCO are keyless alternatives in one style | accepted |
| [0018](0018-logbook-sheet-server-rendered-with-embedded-samples.md) | The logbook sheet is server-rendered with its samples embedded; the profile is in-house SVG; print is one page per dive | accepted |
| [0019](0019-journals-in-a-safe-markdown-subset.md) | Journals are Markdown, rendered by a small in-house renderer that escapes everything first | accepted |
| [0020](0020-trip-membership-through-the-trips-api.md) | Trips group dives; membership is set as a whole through the trips API | accepted |
| [0021](0021-moving-a-dive-drops-its-conditions-snapshot.md) | Moving a dive to another site drops its conditions snapshot; Change site opens the picker on that dive | accepted |
| [0022](0022-verified-rotating-backups.md) | Backups are verified SQLite copies, made daily while the app is used, before imports and on demand | accepted |
| [0023](0023-export-to-subsurface-xml.md) | The log exports as Subsurface XML, the format Subsurface itself writes | accepted; link placement superseded by 0036 |
| [0024](0024-moving-or-deleting-a-site-drops-its-dives-snapshots.md) | Moving a site more than 1 km, or deleting it, drops its dives' conditions snapshots | accepted |
| [0025](0025-friends-test-on-per-person-copies-multi-user-later.md) | A hosted friends test runs one copy per person; multi-user only when a feature needs cross-user data | accepted in part (Garmin first, share links); one copy per person and multi-user later superseded by 0055 |
| [0026](0026-world-topo-fills-inland-gaps-in-the-ocean-basemap.md) | Esri World Topo fills inland gaps in the ocean basemap; missing ocean tiles load as transparent | accepted |
| [0027](0027-gebco-hands-off-to-noaa-charts-zoomed-in.md) | The GEBCO basemap hands off to NOAA charts zoomed in; no free reef-scale depths exist outside US waters | accepted |
| [0028](0028-reef-zones-from-the-allen-coral-atlas.md) | Reef zones from the Allen Coral Atlas, as vector tiles coloured in the browser | accepted |
| [0029](0029-batch-edit-blank-keeps-tags-add.md) | Batch edit sets only what was filled in, adds tags, and changes all listed dives or none | accepted |
| [0030](0030-courses-group-dives-without-merging.md) | Courses group a class's dives without merging them; a course is separate from trips | accepted |
| [0031](0031-tags-stay-free-text-padi-specialties-suggested.md) | Tags stay free text; your tags and PADI's specialty dives are offered as chips | accepted |
| [0032](0032-startup-adds-columns-schema-sql-declares.md) | Startup adds the columns schema.sql declares that an existing database lacks | accepted; superseded by 0055's versioned migrations, kept as migration 1 for logs from before them |
| [0033](0033-sites-carry-area-and-country.md) | Sites carry an area and a country, filled from your nearest named site, else OpenStreetMap | accepted |
| [0034](0034-data-tab-downloads-a-verified-backup.md) | A Data tab downloads a verified backup; the top bar stays as it is | accepted |
| [0035](0035-streets-basemap-from-openstreetmap.md) | A Streets basemap from OpenStreetMap for inland sites | accepted |
| [0036](0036-subsurface-export-lives-on-the-data-tab.md) | The Subsurface export lives on the Data tab, not the logbook header | accepted |
| [0037](0037-logbook-groups-trips-like-courses.md) | The logbook groups a trip's dives under a header, with its courses inside | accepted |
| [0038](0038-satellite-clarity-over-current-imagery.md) | Satellite lays Esri's Clarity imagery over current imagery; missing tiles are 404s | accepted |
| [0039](0039-edit-a-site-on-the-sites-page.md) | Edit a site from the sites page, one site at a time | accepted |
| [0040](0040-inbox-search-takes-gps-coordinates.md) | The Inbox search takes GPS coordinates and drops a new-site pin there | accepted |
| [0041](0041-find-dive-spots-and-thediveapi.md) | "Find dive spots here" in the Inbox, with TheDiveAPI as a keyed fourth POI source | accepted |
| [0042](0042-ship-status-pill-and-find-spots-on-the-map.md) | The map shows whether ship tracking works, and finds dive spots with TheDiveAPI's budget in view | accepted |
| [0043](0043-world-dive-centres-as-a-fifth-poi-source.md) | World Dive Centres is a fifth POI source, one request per press | accepted |
| [0044](0044-wind-particles-and-open-in-windy.md) | Wind particles from NOAA GFS on our own map, and an Open in Windy link | accepted |
| [0045](0045-current-particles-from-copernicus-marine.md) | Current particles from Copernicus Marine through its toolbox | accepted |
| [0046](0046-current-particles-stay-on-water.md) | Current particles stay on OpenStreetMap's water, and reach the model's coast | accepted |
| [0047](0047-hourly-copernicus-ocean-model.md) | The Copernicus layers use the hourly model and show the current hour | accepted |
| [0048](0048-dive-sheet-currents-from-copernicus.md) | The dive sheet's current comes from the Copernicus model, at the dive's hour | accepted |
| [0049](0049-model-sea-temperature-68-to-90-f.md) | The model sea temperature is coloured from 68 to 90 °F | accepted |
| [0050](0050-dive-outlook-per-site.md) | A dive outlook per site: four levels from the forecast, judged against the site's exposure | accepted |
| [0051](0051-combined-dives-group-the-logs-of-one-dive.md) | Combined dives group the logs of one dive on the logbook; nothing is merged | accepted; adding logs and the hint superseded by 0053 |
| [0052](0052-dives-entered-by-hand.md) | A dive entered by hand has its own identity; only such a dive edits its core fields or deletes | accepted |
| [0053](0053-a-combined-dive-takes-more-logs.md) | A combined dive takes more logs, three or more in a row show as a range, and the logbook keeps its place | accepted |
| [0054](0054-hosted-on-one-ec2-instance-built-with-cdk.md) | Hosted on one small EC2 instance, built with CDK, deployed by CI once Frank approves | accepted |
| [0055](0055-one-shared-database-with-an-owner-on-every-row.md) | Friends share one database: every row a person owns carries their account, and sites are shared places | accepted |
| [0056](0056-sign-in-with-passkeys-by-invitation.md) | Sign-in is by passkey only, and accounts come only from an invitation | accepted |
| [0057](0057-buddies-and-dives-done-together.md) | Buddies see each other's dives, and a dive done together shows who was there | accepted |
| [0058](0058-until-passkeys-the-mac-signs-in-one-local-account.md) | Until passkeys, the app signs in one local account, on the Mac only | proposed |
| [0059](0059-uploads-are-read-in-a-locked-down-worker-process.md) | Uploaded exports are read in a separate, locked-down worker process | accepted |
| [0060](0060-how-the-server-runs-and-is-deployed.md) | How the server runs and is deployed: systemd around two containers, scripts from the image | proposed |
| [0061](0061-hardening-after-the-first-review.md) | Hardening after the first review: weekly host updates, an uptime check, dropped privileges, browser headers, CAA/SPF/DMARC, quieter budget alerts | proposed |
| [0062](0062-a-public-front-page.md) | A public front page at `/welcome`; the bare home address leads there when nobody is signed in | accepted |
| [0063](0063-temperature-by-depth-and-the-thermocline.md) | The dive page draws temperature by depth beside the profile, and marks the thermocline when there was one | accepted |
| [0064](0064-garmin-dives-from-fit-files.md) | Garmin dives come in as the watch's own .fit files, and open the picker at their GPS fix | proposed |
| [0065](0065-buddies-first-part.md) | Buddies, first part: asking, sharing a dive, and what a buddy gets | proposed |
| [0066](0066-dives-done-together.md) | Dives done together: matches are worked out on demand, and two people agree on each | proposed |
| [0067](0067-trips-shared-with-buddies.md) | Trips shared with buddies show their shared dives, and nothing of the others | proposed |
