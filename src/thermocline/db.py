"""SQLite access. The schema's single authority is ``schema.sql`` in this package."""

from __future__ import annotations

import sqlite3
from importlib import resources

import click
from flask import Flask, current_app, g
from flask.cli import with_appcontext


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc: BaseException | None = None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def schema_sql() -> str:
    return resources.files("thermocline").joinpath("schema.sql").read_text()


def add_missing_columns(conn: sqlite3.Connection, schema: str) -> list[str]:
    """Add the columns ``schema`` declares that existing tables lack; return them as ``table.column``.

    ``CREATE TABLE IF NOT EXISTS`` leaves an existing table alone, so a log made before a
    column was added to ``schema.sql`` would never get it (ADR 0032). Each column is copied
    from ``schema`` (type, NOT NULL, constant default, foreign key) with ``ALTER TABLE ... ADD
    COLUMN``. Tables missing entirely are left to ``CREATE TABLE``. Raises ``RuntimeError``
    for a column SQLite cannot add to a table with rows: a key, NOT NULL without a default,
    or a non-constant default. CHECK constraints on an added column are not carried.
    """
    want = sqlite3.connect(":memory:")
    added: list[str] = []
    try:
        want.executescript(schema)
        tables = [
            r[0]
            for r in want.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        for table in tables:
            have = {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}
            if not have:
                continue
            fks = {r[3]: r for r in want.execute(f'PRAGMA foreign_key_list("{table}")')}
            for _cid, name, ctype, notnull, default, pk in want.execute(
                f'PRAGMA table_info("{table}")'
            ):
                if name in have:
                    continue
                if pk or (notnull and default is None):
                    raise RuntimeError(
                        f"cannot add {table}.{name} to an existing database "
                        "(a key, or NOT NULL without a default)"
                    )
                ddl = f'ALTER TABLE "{table}" ADD COLUMN "{name}" {ctype}'
                if notnull:
                    ddl += " NOT NULL"
                if default is not None:
                    ddl += f" DEFAULT {default}"
                if name in fks:
                    fk = fks[name]
                    ddl += f' REFERENCES "{fk[2]}"("{fk[4]}") ON DELETE {fk[6]}'
                try:
                    conn.execute(ddl)
                except sqlite3.OperationalError as err:
                    raise RuntimeError(f"cannot add {table}.{name}: {err}") from err
                added.append(f"{table}.{name}")
    finally:
        want.close()
    return added


def init_db(conn: sqlite3.Connection | None = None) -> None:
    """Bring the database up to ``schema.sql``: add missing columns, then missing tables.

    Safe to run repeatedly (``CREATE ... IF NOT EXISTS``; columns only when absent).
    """
    conn = conn or get_db()
    schema = schema_sql()
    add_missing_columns(conn, schema)
    conn.executescript(schema)
    conn.commit()


@click.command("init-db")
@with_appcontext
def init_db_command() -> None:
    """Create missing tables and add missing columns (as at every startup)."""
    init_db()
    click.echo(f"Initialized {current_app.config['DATABASE']}")


def init_app(app: Flask) -> None:
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
    with app.app_context():
        init_db()
