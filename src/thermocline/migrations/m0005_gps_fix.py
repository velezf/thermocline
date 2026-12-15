"""5. A dive keeps the position its computer recorded (ADR 0064): ``gps_lat``, ``gps_lon``."""

from __future__ import annotations

import sqlite3


def up(conn: sqlite3.Connection) -> None:
    for column in ("gps_lat", "gps_lon"):
        conn.execute(f"ALTER TABLE dive ADD COLUMN {column} REAL")
