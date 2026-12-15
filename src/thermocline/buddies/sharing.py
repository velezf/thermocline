"""Who may see a dive or a trip: the values, and the account's default for new ones (ADRs 0057,
0067)."""

from __future__ import annotations

import sqlite3

AUDIENCES = ("private", "buddies")
DEFAULT_AUDIENCE = "buddies"  # for an account that hasn't chosen
SETTING = "dive_audience"


def new_dive_audience(conn: sqlite3.Connection, owner: int) -> str:
    """The audience a dive gets when ``owner`` enters or imports it, and a trip when they make it."""
    row = conn.execute(
        "SELECT value FROM setting WHERE user_id = ? AND key = ?", (owner, SETTING)
    ).fetchone()
    return row[0] if row is not None and row[0] in AUDIENCES else DEFAULT_AUDIENCE


def set_new_dive_audience(conn: sqlite3.Connection, owner: int, audience: str) -> None:
    conn.execute(
        "INSERT INTO setting (user_id, key, value) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
        (owner, SETTING, audience),
    )
