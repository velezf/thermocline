"""SQLite access. The schema's single authority is ``schema.sql`` in this package."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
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


class MigrationError(RuntimeError):
    """The database could not be brought up to date; it is left as it was."""


Backup = Callable[[str], object]


def schema_version(conn: sqlite3.Connection) -> int:
    """The last migration applied (``PRAGMA user_version``; 0 = from before migrations)."""
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _has_tables(conn: sqlite3.Connection) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()
        is not None
    )


def _in_transaction(
    conn: sqlite3.Connection, label: str, work: Callable[[sqlite3.Connection], None], version: int
) -> None:
    """Run ``work`` and set ``user_version`` in one transaction; on any error, roll it all back.

    Foreign keys are off while it runs (rebuilding a table needs that, and the pragma does
    nothing inside a transaction) and checked before the commit.
    """
    conn.commit()
    isolation = conn.isolation_level
    conn.isolation_level = None  # BEGIN and COMMIT are issued here
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            work(conn)
            broken = conn.execute("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise MigrationError(
                    f"{label} would leave {len(broken)} broken foreign key(s), the first in "
                    f"table {broken[0][0]}; rolled back"
                )
            conn.execute(f"PRAGMA user_version = {int(version)}")
            conn.execute("COMMIT")
        except BaseException as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            if isinstance(exc, MigrationError):
                raise
            raise MigrationError(f"{label} failed and was rolled back: {exc}") from exc
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.isolation_level = isolation


def init_db(conn: sqlite3.Connection | None = None, backup: Backup | None = None) -> list[int]:
    """Bring the database up to date; return the numbers of the migrations applied.

    - A new (empty) database is made from ``schema.sql`` at the latest version.
    - An older one is backed up with ``backup("pre-migration")``, then each missing migration
      runs in its own transaction. Without ``backup`` it is refused.
    - One from newer code (a higher version) is refused rather than guessed at.
    """
    from . import migrations

    conn = conn or get_db()
    version, latest = schema_version(conn), migrations.LATEST
    if version > latest:
        raise MigrationError(
            f"the database is at version {version}, newer than this code (version {latest}); "
            "run the newer code, or restore a backup made before it"
        )
    if not _has_tables(conn):
        _in_transaction(
            conn,
            "creating the database",
            lambda c: migrations.execute_script(c, schema_sql()),
            latest,
        )
        return []
    pending = [m for m in migrations.MIGRATIONS if m.number > version]
    if not pending:
        return []
    if backup is None:
        raise MigrationError(
            f"the database is at version {version} and needs migrations "
            f"{pending[0].number}-{latest}, which run only after a backup"
        )
    backup("pre-migration")
    for step in pending:
        _in_transaction(conn, f"migration {step.name}", step.up, step.number)
    return [m.number for m in pending]


@click.command("init-db")
@with_appcontext
def init_db_command() -> None:
    """Bring the database up to date (as at every startup), backing it up first if needed."""
    applied = init_db(backup=current_app.extensions.get("backup"))
    done = f"applied migrations {applied}" if applied else "already up to date"
    click.echo(f"{current_app.config['DATABASE']}: {done}")


def init_app(app: Flask) -> None:
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)


def upgrade(app: Flask) -> None:
    """Bring the app's database up to date at startup, after the features (backups) are loaded."""
    with app.app_context():
        applied = init_db(backup=app.extensions.get("backup"))
    if applied:
        app.logger.warning("database migrated: applied migrations %s", applied)
