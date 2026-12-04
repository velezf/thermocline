-- Migration 2 (ADR 0055), frozen: the accounts table, and every personal table as it is
-- rebuilt with an owner. Copied from schema.sql on 2026-12-04; never edited afterwards.

CREATE TABLE IF NOT EXISTS user (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,             -- the account's own name for itself
    is_admin    INTEGER NOT NULL DEFAULT 0,
    disabled_at TEXT,                      -- set by an admin; a disabled account cannot sign in
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS setting (
    user_id INTEGER NOT NULL REFERENCES user(id),
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);

CREATE TABLE IF NOT EXISTS import_source (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES user(id),
    sha256      TEXT NOT NULL,
    filename    TEXT NOT NULL,
    importer    TEXT NOT NULL,             -- 'shearwater-cloud-db', 'subsurface-xml', ...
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
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (user_id, id)
);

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

CREATE TABLE IF NOT EXISTS dive (
    id               INTEGER PRIMARY KEY,
    user_id          INTEGER NOT NULL REFERENCES user(id),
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
    source_location  TEXT,
    source_site      TEXT,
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
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (user_id, id),
    UNIQUE (user_id, fingerprint),
    FOREIGN KEY (user_id, trip_id) REFERENCES trip(user_id, id),
    FOREIGN KEY (user_id, import_source_id) REFERENCES import_source(user_id, id)
);

CREATE INDEX IF NOT EXISTS dive_start ON dive(user_id, start_local);

CREATE INDEX IF NOT EXISTS dive_site ON dive(site_id);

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

CREATE TABLE IF NOT EXISTS course_dive (
    dive_id   INTEGER PRIMARY KEY,
    user_id   INTEGER NOT NULL REFERENCES user(id),
    course_id INTEGER NOT NULL,
    FOREIGN KEY (user_id, dive_id) REFERENCES dive(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, course_id) REFERENCES course(user_id, id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS course_dive_course ON course_dive(user_id, course_id);

CREATE TABLE IF NOT EXISTS combination (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES user(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (user_id, id)
);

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

CREATE TABLE IF NOT EXISTS raw_log (
    dive_id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES user(id),
    format  TEXT NOT NULL,       -- 'shearwater-sw-pnf' (uncompressed computer log)
    data    BLOB NOT NULL,
    FOREIGN KEY (user_id, dive_id) REFERENCES dive(user_id, id) ON DELETE CASCADE
);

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
