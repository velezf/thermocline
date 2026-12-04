"""2. Accounts (ADR 0055): an owner on every personal row; the existing log is account 1.

SQLite cannot add a two-column foreign key to an existing table, so each personal table is
rebuilt: made anew from ``0002_accounts.sql`` beside the old one, its rows copied with
``user_id = 1``, the old one dropped and the new one renamed into its place. Indexes and
triggers on those tables are made again at the end. The runner keeps foreign keys off while
this runs and checks them all before it commits.
"""

from __future__ import annotations

import re
import sqlite3
from importlib import resources

from thermocline.migrations import split_statements

# Parents before children, so each copy finds what it points at.
REBUILT = (
    "setting",
    "import_source",
    "trip",
    "dive",
    "course",
    "course_dive",
    "combination",
    "combination_dive",
    "sample",
    "raw_log",
    "conditions_snapshot",
    "photo",
)
CREATE_TABLE = re.compile(r"^CREATE TABLE IF NOT EXISTS (\w+) \(")


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]


def up(conn: sqlite3.Connection) -> None:
    sql = resources.files("thermocline.migrations").joinpath("0002_accounts.sql").read_text()
    tables, others = {}, []
    for statement in split_statements(sql):
        body = "\n".join(
            line for line in statement.splitlines() if not line.lstrip().startswith("--")
        ).strip()
        match = CREATE_TABLE.match(body)
        if match:
            tables[match.group(1)] = body
        elif body:
            others.append(body)

    conn.execute(tables.pop("user"))
    conn.execute("INSERT INTO user (id, name, is_admin) VALUES (1, 'Owner', 1)")

    # Their indexes and triggers go with the old tables and are made again below.
    for kind, name in conn.execute(
        "SELECT type, name FROM sqlite_master WHERE type IN ('index', 'trigger') "
        f"AND sql IS NOT NULL AND tbl_name IN ({', '.join('?' * len(REBUILT))})",
        REBUILT,
    ).fetchall():
        conn.execute(f'DROP {kind.upper()} "{name}"')

    # Rename only the new table, leaving other tables' references (by name) alone.
    conn.execute("PRAGMA legacy_alter_table = ON")
    try:
        for table in REBUILT:
            new = f"{table}__new"
            conn.execute(CREATE_TABLE.sub(f"CREATE TABLE {new} (", tables[table], count=1))
            old_cols = set(_columns(conn, table))
            copied = [c for c in _columns(conn, new) if c in old_cols]
            cols = ", ".join(f'"{c}"' for c in copied)
            conn.execute(f'INSERT INTO {new} ({cols}, user_id) SELECT {cols}, 1 FROM "{table}"')
            conn.execute(f'DROP TABLE "{table}"')
            conn.execute(f'ALTER TABLE {new} RENAME TO "{table}"')
    finally:
        conn.execute("PRAGMA legacy_alter_table = OFF")

    for statement in others:
        conn.execute(statement)
