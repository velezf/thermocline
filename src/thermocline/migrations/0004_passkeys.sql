-- Migration 4 (ADR 0056), frozen: passkeys, sessions, invitations and recovery links,
-- challenges and the audit log, and the user's WebAuthn handle (added by the migration's
-- code, with this file's unique index). Copied from schema.sql on 2026-12-04; never edited.

CREATE UNIQUE INDEX IF NOT EXISTS user_webauthn_handle ON user(webauthn_handle);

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

CREATE TABLE IF NOT EXISTS session (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES user(id),
    passkey_id INTEGER REFERENCES passkey(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS session_user ON session(user_id);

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

CREATE TABLE IF NOT EXISTS auth_event (
    id      INTEGER PRIMARY KEY,
    at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    kind    TEXT NOT NULL,
    user_id INTEGER REFERENCES user(id),
    ip      TEXT NOT NULL DEFAULT '',
    detail  TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS auth_event_at ON auth_event(at);
