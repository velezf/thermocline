-- Thermocline schema: the single authority for tables and columns.
-- Units are SI everywhere in storage: metres, degrees Celsius, bar, seconds, kilograms,
-- metres/second. Times are ISO 8601 strings. Dive start times are the computer's local
-- wall-clock time (Shearwater logs carry no time zone); the column is named for that.
-- Display units are a user setting (table `setting`), converted only at the edges.
--
-- Owners (ADR 0055): every row a person owns carries `user_id`, and so do its child rows.
-- Each personal parent table has UNIQUE (user_id, id), and children reference
-- (user_id, <parent>_id), so the database refuses a link across owners even when a query
-- forgets to check. Changes to an existing database are migrations (src/thermocline/migrations/).

-- Accounts. Sign-in is the auth package (ADR 0056; until passkeys, ADR 0058).
CREATE TABLE IF NOT EXISTS user (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,             -- the account's own name for itself
    is_admin    INTEGER NOT NULL DEFAULT 0,
    disabled_at TEXT,                      -- set by an admin; a disabled account cannot sign in
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    -- The WebAuthn user handle (ADR 0056): 32 random bytes, never the id; set with the first
    -- passkey. A passkey on a device is filed under it.
    webauthn_handle BLOB
);
CREATE UNIQUE INDEX IF NOT EXISTS user_webauthn_handle ON user(webauthn_handle);

-- Signing in (ADR 0056): passkeys, server-side sessions, invitations and recovery links,
-- single-use challenges, and the audit log. Owned by the auth package.

-- A passkey: one per credential an account registered; several per account.
CREATE TABLE IF NOT EXISTS passkey (
    id            INTEGER PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES user(id),
    credential_id BLOB NOT NULL UNIQUE,
    public_key    BLOB NOT NULL,             -- COSE, as the authenticator gave it
    sign_count    INTEGER NOT NULL DEFAULT 0,
    transports    TEXT NOT NULL DEFAULT '',  -- comma-separated, as the browser reported them
    backed_up     INTEGER NOT NULL DEFAULT 0, -- 1 = synced (iCloud Keychain, Google, a manager)
    name          TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    last_used_at  TEXT
);
CREATE INDEX IF NOT EXISTS passkey_user ON passkey(user_id);

-- A session: the cookie holds a random token, and only its SHA-256 is kept. It ends at
-- expires_at, at sign-out, or when the passkey that started it is removed.
CREATE TABLE IF NOT EXISTS session (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES user(id),
    passkey_id INTEGER REFERENCES passkey(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS session_user ON session(user_id);

-- An invitation (makes an account) or a recovery link (adds a passkey to one): single-use,
-- for a week; only the token's SHA-256 is kept.
CREATE TABLE IF NOT EXISTS invite (
    id         INTEGER PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    kind       TEXT NOT NULL CHECK (kind IN ('invite', 'recovery')),
    email      TEXT NOT NULL DEFAULT '',      -- whom an invitation is for (a label; nothing is mailed)
    user_id    INTEGER REFERENCES user(id),   -- recovery: the account; invite: the one it made
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT NOT NULL,
    used_at    TEXT
);

-- A WebAuthn challenge: single-use, for five minutes.
CREATE TABLE IF NOT EXISTS auth_challenge (
    id          TEXT PRIMARY KEY,             -- random; the browser sends it back with its answer
    challenge   BLOB NOT NULL,
    purpose     TEXT NOT NULL CHECK (purpose IN ('signin', 'register')),
    user_id     INTEGER REFERENCES user(id),  -- register: the account the passkey is for
    invite_id   INTEGER REFERENCES invite(id),
    user_handle BLOB,                         -- register: the account's WebAuthn handle
    name        TEXT,                         -- register by invitation: the new account's name
    expires_at  TEXT NOT NULL
);

-- The audit log: sign-ins and failed attempts, passkeys added and removed, invitations and
-- recovery links made and used, sessions ended, accounts disabled and enabled.
CREATE TABLE IF NOT EXISTS auth_event (
    id      INTEGER PRIMARY KEY,
    at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    kind    TEXT NOT NULL,
    user_id INTEGER REFERENCES user(id),
    ip      TEXT NOT NULL DEFAULT '',
    detail  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS auth_event_at ON auth_event(at);

-- Two accounts that asked and agreed to see each other's shared dives (ADR 0057): one row per
-- pair, the lower id first. A declined request stays, so it isn't asked again.
CREATE TABLE IF NOT EXISTS buddy (
    user_a       INTEGER NOT NULL REFERENCES user(id),
    user_b       INTEGER NOT NULL REFERENCES user(id),
    requested_by INTEGER NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'accepted', 'declined')),
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    answered_at  TEXT,
    PRIMARY KEY (user_a, user_b),
    CHECK (user_a < user_b),
    CHECK (requested_by IN (user_a, user_b))
);
CREATE INDEX IF NOT EXISTS buddy_user_b ON buddy(user_b);

CREATE TABLE IF NOT EXISTS setting (
    user_id INTEGER NOT NULL REFERENCES user(id),
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);

-- One row per file imported (a Shearwater Cloud .db export, a Subsurface XML, ...).
CREATE TABLE IF NOT EXISTS import_source (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES user(id),
    sha256      TEXT NOT NULL,
    filename    TEXT NOT NULL,
    importer    TEXT NOT NULL,             -- 'shearwater-cloud-db', 'garmin-fit', ...
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    dives_added INTEGER NOT NULL DEFAULT 0,
    dives_seen  INTEGER NOT NULL DEFAULT 0,
    UNIQUE (user_id, id)
);

CREATE TABLE IF NOT EXISTS trip (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES user(id),
    name       TEXT NOT NULL,
    journal    TEXT NOT NULL DEFAULT '',   -- Markdown
    -- Who may see it, as a dive's (ADR 0067): a buddy sees it with its shared dives only.
    audience     TEXT NOT NULL DEFAULT 'private' CHECK (audience IN ('private', 'buddies')),
    notes_shared INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (user_id, id)
);
-- A trip's dives stay when it goes. (ON DELETE SET NULL on a two-column key would null the
-- dive's owner too, so a trigger clears just trip_id.)
CREATE TRIGGER IF NOT EXISTS trip_delete_keeps_dives
BEFORE DELETE ON trip
BEGIN
    UPDATE dive SET trip_id = NULL WHERE user_id = OLD.user_id AND trip_id = OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS import_source_delete_keeps_dives
BEFORE DELETE ON import_source
BEGIN
    UPDATE dive SET import_source_id = NULL
    WHERE user_id = OLD.user_id AND import_source_id = OLD.id;
END;

-- A place, in one catalog shared by everyone (ADR 0055): somewhere dived, or somewhere on a
-- wishlist. Each person's wishlist flag and notes are their own, in site_note.
CREATE TABLE IF NOT EXISTS site (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    lat        REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
    lon        REAL NOT NULL CHECK (lon BETWEEN -180 AND 180),
    kind       TEXT NOT NULL DEFAULT 'other',  -- reef | wreck | shore | wall | quarry | spring | other
    source     TEXT NOT NULL DEFAULT 'manual', -- manual | poi
    poi_id     INTEGER REFERENCES poi(id) ON DELETE SET NULL,
    -- Who added it, never shown to anyone else; null only in a "my data" copy, for a site
    -- someone else added. They (or an admin, for a shared site) change its place.
    created_by INTEGER REFERENCES user(id),
    -- shared: everyone signed in finds it and may log dives there; private: only its creator.
    visibility TEXT NOT NULL DEFAULT 'shared' CHECK (visibility IN ('shared', 'private')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    -- Where it is, for grouping Country > Area > Site (ADR 0033). Area is the dive
    -- destination ("Key Largo", "Bonaire"); both are filled when the site is made.
    area       TEXT NOT NULL DEFAULT '',
    country    TEXT NOT NULL DEFAULT ''
);

-- A person's own note on a site: "want to dive" and their notes.
CREATE TABLE IF NOT EXISTS site_note (
    user_id  INTEGER NOT NULL REFERENCES user(id),
    site_id  INTEGER NOT NULL REFERENCES site(id) ON DELETE CASCADE,
    wishlist INTEGER NOT NULL DEFAULT 0,       -- 1 = "want to dive"
    notes    TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, site_id)
);
CREATE TRIGGER IF NOT EXISTS site_note_needs_a_visible_site
BEFORE INSERT ON site_note
WHEN NOT EXISTS (
    SELECT 1 FROM site
    WHERE id = NEW.site_id AND (visibility = 'shared' OR created_by = NEW.user_id)
)
BEGIN
    SELECT RAISE(ABORT, 'a note can go only on a shared site or the person''s own private site');
END;
-- A site someone else dives or notes stays shared.
CREATE TRIGGER IF NOT EXISTS site_stays_shared_while_others_use_it
BEFORE UPDATE OF visibility ON site
WHEN NEW.visibility = 'private' AND (
    EXISTS (SELECT 1 FROM dive WHERE site_id = NEW.id AND user_id IS NOT NEW.created_by)
    OR EXISTS (SELECT 1 FROM site_note WHERE site_id = NEW.id AND user_id IS NOT NEW.created_by)
)
BEGIN
    SELECT RAISE(ABORT, 'someone else dives or notes this site, so it stays shared');
END;

CREATE TABLE IF NOT EXISTS dive (
    id               INTEGER PRIMARY KEY,
    user_id          INTEGER NOT NULL REFERENCES user(id),
    -- Stable identity across re-imports: '<serial>:<libdivecomputer fingerprint hex>', or for a
    -- Garmin dive '<serial>:<start time hex>' (ADR 0064); unique within one person's log (UNIQUE
    -- below), so a re-import adds nothing (ADR 0005).
    fingerprint      TEXT NOT NULL,
    computer_vendor  TEXT,
    computer_model   TEXT,
    computer_serial  TEXT,
    dive_number      INTEGER,
    start_local      TEXT NOT NULL,         -- ISO 8601, computer wall-clock, no offset
    duration_s       INTEGER,
    max_depth_m      REAL,
    avg_depth_m      REAL,
    min_temp_c       REAL,
    max_temp_c       REAL,
    surface_pressure_bar REAL,
    dive_mode        TEXT,                  -- oc | ccr | gauge | freedive ...
    gases_json       TEXT NOT NULL DEFAULT '[]',  -- [{"o2": 0.32, "he": 0.0}]
    site_id          INTEGER REFERENCES site(id) ON DELETE SET NULL,
    trip_id          INTEGER,               -- the owner's trip (key below)
    -- Free text the source carried, used to suggest a site (never authoritative).
    source_location  TEXT,
    source_site      TEXT,
    -- Where the computer had a GPS fix: where the dive started, else where it ended. It opens
    -- the site picker there (ADR 0064); it is never the dive's site.
    gps_lat          REAL,
    gps_lon          REAL,
    -- Logbook fields (user-editable).
    title            TEXT NOT NULL DEFAULT '',   -- your name for the dive, shown on its sheet
    buddy            TEXT NOT NULL DEFAULT '',
    divemaster       TEXT NOT NULL DEFAULT '',
    rating           INTEGER CHECK (rating BETWEEN 0 AND 5),
    visibility_m     REAL,
    weight_kg        REAL,
    suit             TEXT NOT NULL DEFAULT '',
    tank             TEXT NOT NULL DEFAULT '',
    start_pressure_bar REAL,
    end_pressure_bar REAL,
    entry            TEXT NOT NULL DEFAULT '',   -- boat | shore | ...
    tags             TEXT NOT NULL DEFAULT '',   -- comma-separated
    journal          TEXT NOT NULL DEFAULT '',   -- Markdown
    import_source_id INTEGER,               -- the owner's import (key below)
    -- Who may see it (ADR 0057); 'private' unless something sets it. Which fields a buddy gets
    -- is buddies/access.py; the journal only with notes_shared.
    audience         TEXT NOT NULL DEFAULT 'private' CHECK (audience IN ('private', 'buddies')),
    notes_shared     INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (user_id, id),
    UNIQUE (user_id, fingerprint),
    FOREIGN KEY (user_id, trip_id) REFERENCES trip(user_id, id),
    FOREIGN KEY (user_id, import_source_id) REFERENCES import_source(user_id, id)
);
CREATE INDEX IF NOT EXISTS dive_start ON dive(user_id, start_local);
-- A dive's site is a shared one or its owner's own private one.
CREATE TRIGGER IF NOT EXISTS dive_site_must_be_visible
BEFORE INSERT ON dive
WHEN NEW.site_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM site
    WHERE id = NEW.site_id AND (visibility = 'shared' OR created_by = NEW.user_id)
)
BEGIN
    SELECT RAISE(ABORT, 'a dive can use only a shared site or its owner''s own private site');
END;
CREATE TRIGGER IF NOT EXISTS dive_site_must_stay_visible
BEFORE UPDATE OF site_id ON dive
WHEN NEW.site_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM site
    WHERE id = NEW.site_id AND (visibility = 'shared' OR created_by = NEW.user_id)
)
BEGIN
    SELECT RAISE(ABORT, 'a dive can use only a shared site or its owner''s own private site');
END;
CREATE INDEX IF NOT EXISTS dive_site ON dive(site_id);

-- A class or course (e.g. PADI Advanced Open Water Diver). It groups training dives and
-- never merges them: each dive keeps its own record and profile. Separate from trips, so a
-- course can sit inside a trip (ADR 0030).
CREATE TABLE IF NOT EXISTS course (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES user(id),
    name       TEXT NOT NULL,
    agency     TEXT NOT NULL DEFAULT '',   -- PADI | SSI | NAUI | ...
    instructor TEXT NOT NULL DEFAULT '',
    journal    TEXT NOT NULL DEFAULT '',   -- Markdown
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (user_id, id)
);

-- Course membership: a dive is in at most one course (dive_id is the key).
CREATE TABLE IF NOT EXISTS course_dive (
    dive_id   INTEGER PRIMARY KEY,
    user_id   INTEGER NOT NULL REFERENCES user(id),
    course_id INTEGER NOT NULL,
    FOREIGN KEY (user_id, dive_id) REFERENCES dive(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, course_id) REFERENCES course(user_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS course_dive_course ON course_dive(user_id, course_id);

-- What two divers said about their two dives being one dive done together (ADR 0066): a row per
-- pair, the lower account first; each person's answer is their own, null until they give it.
CREATE TABLE IF NOT EXISTS dived_with (
    dive_a     INTEGER NOT NULL,
    user_a     INTEGER NOT NULL,
    said_a     TEXT CHECK (said_a IN ('yes', 'no')),
    dive_b     INTEGER NOT NULL,
    user_b     INTEGER NOT NULL,
    said_b     TEXT CHECK (said_b IN ('yes', 'no')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (dive_a, dive_b),
    CHECK (user_a < user_b),
    FOREIGN KEY (user_a, dive_a) REFERENCES dive(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_b, dive_b) REFERENCES dive(user_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS dived_with_b ON dived_with(user_b, dive_b);
CREATE INDEX IF NOT EXISTS dived_with_a ON dived_with(user_a, dive_a);

-- A combined dive: two or more logs of one dive (split by a brief surfacing, or the same dive
-- on two computers) shown as one row on the logbook list. A grouping only: each part keeps its
-- own dive row, samples, raw log and conditions snapshot, and removing it loses nothing
-- (ADR 0051).
CREATE TABLE IF NOT EXISTS combination (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES user(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (user_id, id)
);

-- Combination parts: a dive is in at most one combination (dive_id is the key). A combination
-- left with fewer than two parts (a part's dive deleted) is removed by the trigger.
CREATE TABLE IF NOT EXISTS combination_dive (
    dive_id        INTEGER PRIMARY KEY,
    user_id        INTEGER NOT NULL REFERENCES user(id),
    combination_id INTEGER NOT NULL,
    FOREIGN KEY (user_id, dive_id) REFERENCES dive(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, combination_id) REFERENCES combination(user_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS combination_dive_combination
    ON combination_dive(user_id, combination_id);
CREATE TRIGGER IF NOT EXISTS combination_needs_two_parts
AFTER DELETE ON combination_dive
WHEN (SELECT count(*) FROM combination_dive WHERE combination_id = OLD.combination_id) < 2
BEGIN
    DELETE FROM combination WHERE id = OLD.combination_id;
END;

-- Profile samples, one row per sample time.
CREATE TABLE IF NOT EXISTS sample (
    dive_id      INTEGER NOT NULL,
    user_id      INTEGER NOT NULL REFERENCES user(id),
    t_s          INTEGER NOT NULL,
    depth_m      REAL,
    temp_c       REAL,
    pressure_bar REAL,          -- first transmitter, if any
    ppo2         REAL,
    cns          REAL,          -- fraction 0..1
    ndl_s        INTEGER,       -- no-deco limit remaining, if reported
    deco_stop_m  REAL,          -- current deco stop depth, if in deco
    tts_s        INTEGER,
    PRIMARY KEY (dive_id, t_s),
    FOREIGN KEY (user_id, dive_id) REFERENCES dive(user_id, id) ON DELETE CASCADE
) WITHOUT ROWID;

-- The original bytes each dive was parsed from, so a better parser can re-run later.
CREATE TABLE IF NOT EXISTS raw_log (
    dive_id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES user(id),
    format  TEXT NOT NULL,       -- 'shearwater-sw-pnf' (uncompressed computer log), 'garmin-fit'
    data    BLOB NOT NULL,
    FOREIGN KEY (user_id, dive_id) REFERENCES dive(user_id, id) ON DELETE CASCADE
);

-- Ocean conditions captured once for a dive's place and time, then kept fixed.
CREATE TABLE IF NOT EXISTS conditions_snapshot (
    dive_id              INTEGER PRIMARY KEY,
    user_id              INTEGER NOT NULL REFERENCES user(id),
    captured_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    sst_c                REAL,
    current_speed_ms     REAL,
    current_dir_deg      REAL,  -- direction the current flows TOWARD, degrees true
    chlorophyll_mg_m3    REAL,
    kd490_per_m          REAL,  -- diffuse attenuation at 490 nm (water clarity proxy)
    wave_height_m        REAL,
    moon_phase           REAL,  -- 0 new, 0.5 full
    moon_illumination    REAL,  -- 0..1
    dhw_c_weeks          REAL,  -- NOAA Coral Reef Watch degree heating weeks
    bleaching_alert      TEXT,  -- CRW alert label ('No Stress' .. 'Alert Level 5')
    sources_json         TEXT NOT NULL DEFAULT '{}', -- which dataset/date answered each value
    FOREIGN KEY (user_id, dive_id) REFERENCES dive(user_id, id) ON DELETE CASCADE
);

-- Points of interest pulled from open datasets (dive spots, wrecks, dive shops).
CREATE TABLE IF NOT EXISTS poi (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,     -- divespot | wreck | obstruction | dive_shop
    name        TEXT,
    lat         REAL NOT NULL,
    lon         REAL NOT NULL,
    depth_m     REAL,
    description TEXT NOT NULL DEFAULT '',
    url         TEXT,
    source      TEXT NOT NULL,     -- osm | noaa | wikidata | thediveapi | divecentres
    source_ref  TEXT NOT NULL,     -- id within the source
    fetched_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (source, source_ref)
);
CREATE INDEX IF NOT EXISTS poi_latlon ON poi(lat, lon);

CREATE TABLE IF NOT EXISTS photo (
    id       INTEGER PRIMARY KEY,
    user_id  INTEGER NOT NULL REFERENCES user(id),
    dive_id  INTEGER,
    trip_id  INTEGER,
    path     TEXT NOT NULL,      -- relative to instance/photos/
    caption  TEXT NOT NULL DEFAULT '',
    taken_at TEXT,
    FOREIGN KEY (user_id, dive_id) REFERENCES dive(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, trip_id) REFERENCES trip(user_id, id) ON DELETE CASCADE
);

-- Which way a site faces open water, for the dive outlook (ADR 0050): metres of sea along
-- each bearing from the site, worked out from OpenStreetMap's water polygons. Worked out
-- again when the site moves (outlook/exposure.py `MOVED_M`).
CREATE TABLE IF NOT EXISTS site_exposure (
    site_id      INTEGER PRIMARY KEY REFERENCES site(id) ON DELETE CASCADE,
    lat          REAL NOT NULL,              -- the site's position when worked out
    lon          REAL NOT NULL,
    inland       INTEGER NOT NULL DEFAULT 0, -- 1 = no sea near it (lake, spring, quarry)
    fetch_m_json TEXT NOT NULL DEFAULT '[]', -- metres per bearing: 0, 10, ... 350 degrees true
    computed_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    source       TEXT NOT NULL               -- what it was worked out from
);
