"""4. Passkeys (ADR 0056): sign-in tables, and each account's WebAuthn handle.

Nothing is rebuilt: ``user`` gains ``webauthn_handle`` (unique, null until the first passkey)
and the new tables are made from ``0004_passkeys.sql``.
"""

from __future__ import annotations

import sqlite3
from importlib import resources

from thermocline.migrations import execute_script


def up(conn: sqlite3.Connection) -> None:
    conn.execute("ALTER TABLE user ADD COLUMN webauthn_handle BLOB")
    execute_script(
        conn, resources.files("thermocline.migrations").joinpath("0004_passkeys.sql").read_text()
    )
