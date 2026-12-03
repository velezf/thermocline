# 0055: Friends share one database: every row a person owns carries their account, and sites are shared places

Status: accepted, 2026-12-03

## Context

Frank, 2026-12-03:

- "built ready for multiple friends";
- "whats the enterprise way to handle this - thinking like strava someday";
- "what about shared sites as part of the db design, the idea if for individuals to
  "share" a dive like a ride gets shared in strava as in you can see it was completed
  together thats the goal."

ADR 0025 proposed one copy of the app per person, with multi-user built only once a
feature needs two people's data together. Dives done together (ADR 0057) are such a
feature, and they work best when friends log at the same site record. Changing the data
model later costs more once friends have logs in it. The app is single-user today
(ADR 0002): one SQLite file, app-wide settings, one AIS watch area.

## Decision

- **One shared database, with an owner on every personal row.** This is the shared-schema
  pattern that consumer apps with a social layer use.
  - A new `user` table holds accounts. Sign-in is ADR 0056.
  - Every table holding a person's own data gets
    `user_id INTEGER NOT NULL REFERENCES user(id)`: `setting`, `import_source`, `trip`,
    `dive`, `course`, `combination` and `photo`.
  - Their child tables get it too: `sample`, `raw_log`, `conditions_snapshot`,
    `course_dive` and `combination_dive`. Every query and index can then filter by owner
    without a join.
- **The database refuses links across owners.**
  - Each personal parent table carries `UNIQUE (user_id, id)`.
  - Personal children reference `(user_id, <parent>_id)` through composite foreign keys.
  - So a dive cannot join someone else's trip, course or combination, even if a query
    forgets to check.
- **Sites are shared places.**
  - **A shared catalog.** `site` holds places: name, position, kind, area, country and its
    POI link (ADRs 0006, 0033). Each site records `created_by` (an account) and a
    `visibility`:
    - `shared`: everyone signed in can find it and log dives there;
    - `private`: only its creator sees it, for a spot someone wants to keep to themselves.
  - **New sites are shared by default.** Dive sites are public places, and dives done
    together depend on people using the same site. The add-site form has a "keep private"
    option.
  - **Personal notes stay personal.** The wishlist flag and notes move to
    `site_note (user_id, site_id, wishlist, notes)`, so each person keeps their own.
  - **Who may edit.** A shared site's name, position and kind can be changed by its creator
    and by admins. Everyone else sees it read-only; suggesting an edit comes later. Who
    added a shared site isn't shown to other people.
  - **Duplicates.** Adding a site near a shared one offers the existing site first, as the
    picker already suggests sites. An admin tool for merging duplicates comes later.
  - **The database keeps sites consistent.** Triggers enforce:
    - a dive may point only at a shared site, or at its owner's own private site;
    - a site can't be made private while someone else's dive uses it.

    Deleting a site that other people's dives use answers 409.
  - **Site exposure** (worked out from OpenStreetMap per site, ADR 0050) is shared with the
    site.
  - **Frank's existing sites** become shared sites created by him. He marks private any he
    wants to keep to himself.
- **Dives done together** (ADR 0057) are the one deliberate link between owners.
  - A group joins dives from different accounts.
  - Each membership row belongs to its member, and can name only the member's own dive
    (composite foreign key). Nobody can put someone else's dive in a group.
- **Uniqueness is per person.** `dive.fingerprint` becomes unique per owner
  (`UNIQUE (user_id, fingerprint)`). A re-import is still idempotent (ADR 0005), within
  one person's log.
- **Shared, not owned:**
  - sites and their exposure (above);
  - `poi`, the open datasets;
  - the ocean-model caches;
  - the AIS relay: one aisstream connection, with each person's watch area as a filter on
    it (ADR 0013, revised in the stream);
  - the Nominatim throttle, one per process (ADR 0008).
- **Access is checked in one place.**
  - The signed-in account comes from the session (ADR 0056), never from a request
    parameter.
  - Owned queries take the owner from one helper, `current_owner()`.
  - Another person's dive, trip or private site answers 404, the same as a missing one.
    Never 403, which would confirm the id exists.
- **Private by default.** Every route needs a signed-in account, except a short allowlist:
  - sign-in;
  - opening an invite;
  - static files;
  - `/healthz`;
  - `/favicon.ico`.

  A new route is private without anyone remembering to make it so.
- **Isolation tests that can fail.**
  - A two-account fixture gives accounts A and B their own dives, trips, courses,
    combinations and private sites.
  - Every route in `app.url_map` is called as B with A's ids. It must not show or change
    A's data, except what ADR 0057 lets buddies see.
  - A test fails when a route is neither covered nor on the public allowlist.
- **Versioned migrations.** Adding owners means rebuilding tables, because SQLite cannot add
  a composite foreign key with `ALTER TABLE`. The add-missing-columns upgrade
  (ADR 0032) cannot do that.
  - Numbered migration files are applied in order and tracked by `PRAGMA user_version`.
  - Each one runs in a transaction, after a backup.
  - The first migration gives every personal row to Frank's account, and his sites become
    shared sites he created.
- **SQLite stays for now,** in WAL mode (readers don't block the writer), with one app
  process (ADR 0054). It moves to PostgreSQL, with row-level security as a second guard,
  once any of these holds:
  - several people's writes start to contend;
  - a social feature needs queries SQLite handles poorly;
  - more than one app process is needed.

  That move gets its own ADR. The owner model above is what keeps it mechanical.
- **Admin.**
  - Frank's account is an admin: it invites and disables accounts, and edits or merges
    shared sites.
  - The app has no admin view of another person's log.
  - As the operator, Frank can still read the database on the server. The invite page tells
    friends so.
- **Settings move to the account:** units, the map's home view and the AIS watch area.

## Alternatives

- **Sites owned per person** (this ADR's first draft): each friend keeps their own copy of
  Salt Pier. Dives done together could then be matched only by distance, and nobody would
  benefit from anyone else's site work.
- **Every site shared, with no private option:** simpler, but someone's secret shore entry
  or private quarry would become everyone's.
- **A database per person** (offered 2026-12-03): the strongest isolation, and today's
  queries stay as they are.
  - Shared sites and dives done together would need queries across files, and every
    migration would run once per file.
  - It is the pattern for business customers (one database per company), not for a
    consumer social app.
- **One copy of the app per person** (ADR 0025, decision 2): the same limits, plus one
  process per person.
- **An owner only on the top-level tables**, with children found through their parent:
  - fewer columns;
  - but every child query needs a join to check ownership;
  - and the database could not refuse cross-owner links.
- **PostgreSQL now**, on RDS or in a container on the instance. This is the end state at
  enterprise scale, but:
  - RDS adds $12 a month or more, which doubles the bill for a handful of friends;
  - local development and the tests would need a database server.

## Evidence

- **Frank, 2026-12-03,** quoted in Context.
- **ADR 0025's size estimate** (2026-11-30): 9 tables without an owner, about 66
  statements.
- **Re-measured 2026-12-03:**
  - 14 per-person tables; courses, combinations and site exposure have come since. Two of
    them, sites and site exposure, become shared under this ADR.
  - About 123 lines of SQL name those tables: logbook 62, api 38, importers 8, outlook 5,
    ocean 5, export 4, backup 1. Counted with `grep -E "(FROM|INTO|UPDATE|JOIN) <table>"`
    over `src/thermocline`.

## Consequences

- **This is the largest change since the start.** It is built and merged before any
  friend's data exists, so the only real data to migrate is Frank's.
- **`/sites` lists your sites:** the ones you dived, wishlisted or added. The shared catalog
  is reached through search and the map.
- **The Data tab's download (ADR 0034) becomes "my data":** a file of the person's own rows
  and the sites their dives use, not a copy of the shared database. Whole-database backups
  are an operator task (ADR 0054).
- **Supersedes** ADR 0002's single-user design and ADR 0025's decisions 2 and 4.
  ADR 0025's Garmin-first and share-link points stand. ADR 0006's wishlist flag on the site
  moves to `site_note`.
