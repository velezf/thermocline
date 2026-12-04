"""3. Shared sites (ADR 0055): each site gets a creator and a visibility; wishlist and notes
become each person's own ``site_note``.

Existing sites become shared sites created by the first admin (account 1 for a log migrated
from before accounts), and their wishlist flag and notes become that account's notes. The site
table is rebuilt (the visibility CHECK cannot be added to an existing table), as in migration 2.
"""

from __future__ import annotations

import re
import sqlite3
from importlib import resources

from thermocline.migrations import split_statements

CREATE_TABLE = re.compile(r"^CREATE TABLE IF NOT EXISTS (\w+) \(")


def _owner_of_existing_sites(conn: sqlite3.Connection) -> int | None:
    row = conn.execute(
        "SELECT COALESCE((SELECT min(id) FROM user WHERE is_admin = 1), (SELECT min(id) FROM user))"
    ).fetchone()
    if row[0] is not None:
        return row[0]
    if conn.execute("SELECT 1 FROM site").fetchone() is None:
        return None
    return conn.execute("INSERT INTO user (name, is_admin) VALUES ('Owner', 1)").lastrowid


def up(conn: sqlite3.Connection) -> None:
    sql = resources.files("thermocline.migrations").joinpath("0003_shared_sites.sql").read_text()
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

    owner = _owner_of_existing_sites(conn)
    conn.execute(tables["site_note"])
    if owner is not None:
        conn.execute(
            "INSERT INTO site_note (user_id, site_id, wishlist, notes) "
            "SELECT ?, id, wishlist, notes FROM site WHERE wishlist <> 0 OR notes <> ''",
            (owner,),
        )

    conn.execute("PRAGMA legacy_alter_table = ON")  # leave other tables' references alone
    try:
        conn.execute(CREATE_TABLE.sub("CREATE TABLE site__new (", tables["site"], count=1))
        old = {r[1] for r in conn.execute("PRAGMA table_info(site)")}
        copied = [r[1] for r in conn.execute("PRAGMA table_info(site__new)") if r[1] in old]
        cols = ", ".join(f'"{c}"' for c in copied)
        conn.execute(
            f"INSERT INTO site__new ({cols}, created_by, visibility) "
            f"SELECT {cols}, ?, 'shared' FROM site",
            (owner,),
        )
        conn.execute("DROP TABLE site")
        conn.execute("ALTER TABLE site__new RENAME TO site")
    finally:
        conn.execute("PRAGMA legacy_alter_table = OFF")

    for statement in others:
        conn.execute(statement)
