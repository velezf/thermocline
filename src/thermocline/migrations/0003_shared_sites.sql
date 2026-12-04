-- Migration 3 (ADR 0055), frozen: sites as shared places (a creator and a visibility), each
-- person's own site_note, and the triggers that keep dives and notes on visible sites.
-- Copied from schema.sql on 2026-12-04; never edited afterwards.

CREATE TABLE IF NOT EXISTS site (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    lat        REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
    lon        REAL NOT NULL CHECK (lon BETWEEN -180 AND 180),
    kind       TEXT NOT NULL DEFAULT 'other',  -- reef | wreck | shore | wall | quarry | spring | other
    source     TEXT NOT NULL DEFAULT 'manual', -- manual | poi
    poi_id     INTEGER REFERENCES poi(id) ON DELETE SET NULL,
    created_by INTEGER REFERENCES user(id),
    visibility TEXT NOT NULL DEFAULT 'shared' CHECK (visibility IN ('shared', 'private')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    area       TEXT NOT NULL DEFAULT '',
    country    TEXT NOT NULL DEFAULT ''
);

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

CREATE TRIGGER IF NOT EXISTS site_stays_shared_while_others_use_it
BEFORE UPDATE OF visibility ON site
WHEN NEW.visibility = 'private' AND (
    EXISTS (SELECT 1 FROM dive WHERE site_id = NEW.id AND user_id IS NOT NEW.created_by)
    OR EXISTS (SELECT 1 FROM site_note WHERE site_id = NEW.id AND user_id IS NOT NEW.created_by)
)
BEGIN
    SELECT RAISE(ABORT, 'someone else dives or notes this site, so it stays shared');
END;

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
