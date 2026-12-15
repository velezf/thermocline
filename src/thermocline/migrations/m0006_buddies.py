"""6. Buddies (ADR 0057): who is whose buddy, and who may see each dive.

Dives already in a log are open to buddies, as new ones are by default (``buddies.sharing``,
ADR 0065); nobody has a buddy yet when this runs. Their journals are not shared.
"""

from __future__ import annotations

import sqlite3


def up(conn: sqlite3.Connection) -> None:
    conn.execute(
        "ALTER TABLE dive ADD COLUMN audience TEXT NOT NULL DEFAULT 'private' "
        "CHECK (audience IN ('private', 'buddies'))"
    )
    conn.execute("UPDATE dive SET audience = 'buddies'")
    conn.execute("ALTER TABLE dive ADD COLUMN notes_shared INTEGER NOT NULL DEFAULT 0")
    conn.execute(
        """
        CREATE TABLE buddy (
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
        )
        """
    )
    conn.execute("CREATE INDEX buddy_user_b ON buddy(user_b)")
