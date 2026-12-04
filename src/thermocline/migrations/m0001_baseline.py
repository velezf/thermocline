"""1. Baseline: a log from before migrations gets the schema as of 2026-12-04.

``0001_baseline.sql`` is ``schema.sql`` as it stood then, frozen. Existing tables gain the
columns they lack (ADR 0032's upgrade), then missing tables, indexes and triggers are made.
"""

from __future__ import annotations

import sqlite3
from importlib import resources

from thermocline.db import add_missing_columns
from thermocline.migrations import execute_script


def up(conn: sqlite3.Connection) -> None:
    baseline = resources.files("thermocline.migrations").joinpath("0001_baseline.sql").read_text()
    add_missing_columns(conn, baseline)
    execute_script(conn, baseline)
