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


def init_db(conn: sqlite3.Connection | None = None) -> None:
    """Create any missing tables. Safe to run repeatedly (CREATE ... IF NOT EXISTS)."""
    conn = conn or get_db()
    conn.executescript(schema_sql())
    conn.commit()


@click.command("init-db")
@with_appcontext
def init_db_command() -> None:
    """Create the database tables if they do not exist."""
    init_db()
    click.echo(f"Initialized {current_app.config['DATABASE']}")


def init_app(app: Flask) -> None:
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
    with app.app_context():
        init_db()
