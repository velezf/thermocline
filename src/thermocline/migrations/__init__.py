"""Versioned migrations (ADR 0055): numbered steps that bring an older database forward.

Each step is a module ``mNNNN_<what>.py`` here with ``up(conn)``. ``db.init_db`` runs the
steps a database lacks, in order, after a backup, each in its own transaction with foreign
keys checked before it commits, and records the last one in ``PRAGMA user_version``.

A new database is made from ``schema.sql`` at ``LATEST``, so ``schema.sql`` must always equal
what every migration together produces; tests/test_migrations.py compares the two.

Migration 1 is the baseline. A log from before migrations (version 0) gets the schema as it
stood on 2026-12-04 (``0001_baseline.sql``, frozen) through ADR 0032's add-missing-columns
upgrade. A released migration is never edited; the next change is a new migration.
"""

from __future__ import annotations

import importlib
import pkgutil
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

NAME_RE = re.compile(r"^m(\d{4})_[a-z0-9_]+$")


@dataclass(frozen=True)
class Migration:
    number: int
    name: str
    up: Callable[[sqlite3.Connection], None]


def split_statements(sql: str) -> list[str]:
    """The statements in ``sql``, each whole (``sqlite3.complete_statement`` finds where each
    ends, including a trigger's ``BEGIN ... END;``). Raises ``ValueError`` on an unfinished one.
    """
    statements, statement = [], ""
    for line in sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            statements.append(statement)
            statement = ""
    if any(part.strip() and not part.strip().startswith("--") for part in statement.splitlines()):
        raise ValueError(f"unfinished SQL statement: {statement.strip()[:80]}")
    return statements


def execute_script(conn: sqlite3.Connection, sql: str) -> None:
    """Run ``sql`` one statement at a time, inside the caller's transaction (``executescript``
    would commit first)."""
    for statement in split_statements(sql):
        conn.execute(statement)


def _discover() -> list[Migration]:
    found = []
    for info in pkgutil.iter_modules(__path__):
        match = NAME_RE.match(info.name)
        if match:
            module = importlib.import_module(f"{__name__}.{info.name}")
            found.append(Migration(int(match.group(1)), info.name, module.up))
    return sorted(found, key=lambda m: m.number)


MIGRATIONS: list[Migration] = _discover()
LATEST: int = MIGRATIONS[-1].number if MIGRATIONS else 0
