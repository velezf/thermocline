"""8. Who may see a trip (ADR 0067), as migration 6 did for dives: trips already in a log are open
to buddies, without their journals."""

from __future__ import annotations

import sqlite3


def up(conn: sqlite3.Connection) -> None:
    conn.execute(
        "ALTER TABLE trip ADD COLUMN audience TEXT NOT NULL DEFAULT 'private' "
        "CHECK (audience IN ('private', 'buddies'))"
    )
    conn.execute("UPDATE trip SET audience = 'buddies'")
    conn.execute("ALTER TABLE trip ADD COLUMN notes_shared INTEGER NOT NULL DEFAULT 0")
