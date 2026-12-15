"""7. Dives done together (ADR 0066): what each of two divers said about their two dives."""

from __future__ import annotations

import sqlite3


def up(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE dived_with (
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
        )
        """
    )
    conn.execute("CREATE INDEX dived_with_b ON dived_with(user_b, dive_b)")
    conn.execute("CREATE INDEX dived_with_a ON dived_with(user_a, dive_a)")
