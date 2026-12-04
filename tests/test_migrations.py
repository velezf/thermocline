"""Versioned migrations (ADR 0055): numbered steps tracked by ``PRAGMA user_version``.

A new database is made from ``schema.sql`` at the latest version. An older one is backed up,
then brought forward one migration at a time, each in its own transaction. A log made before
migrations existed (version 0) starts from the baseline, migration 1.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from importlib import resources
from pathlib import Path

import pytest

from thermocline import create_app, migrations
from thermocline.db import MigrationError, connect, init_db, schema_sql, schema_version


class Backups:
    """Stands in for the backup feature; records each call and the version it found."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.calls: list[tuple[str, int]] = []

    def __call__(self, label: str) -> Path:
        with closing(sqlite3.connect(self.db_path)) as c:
            self.calls.append((label, c.execute("PRAGMA user_version").fetchone()[0]))
        return self.db_path


def legacy_log(path: Path) -> sqlite3.Connection:
    """A log from before migrations (version 0) and before dive titles and courses existed."""
    conn = connect(str(path))
    conn.executescript(resources.files(migrations).joinpath("0001_baseline.sql").read_text())
    conn.executescript(
        "DROP TABLE course_dive; DROP TABLE course; ALTER TABLE dive DROP COLUMN title;"
    )
    conn.execute(
        "INSERT INTO dive (fingerprint, start_local, buddy) VALUES ('x:1', '2025-06-01T10:00', 'Sam')"
    )
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    return conn


def signature(conn: sqlite3.Connection) -> dict:
    """Every table's columns, foreign keys and indexes, and every trigger, as SQLite reports them.

    Columns are compared by name, not position: a column added to an existing table goes last
    (ALTER TABLE ... ADD COLUMN), wherever schema.sql declares it.
    """
    sig: dict = {}
    for (table,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ):
        indexes = {}
        for row in conn.execute(f'PRAGMA index_list("{table}")'):
            cols = [r[2] for r in conn.execute(f'PRAGMA index_info("{row[1]}")')]
            name = row[1] if not row[1].startswith("sqlite_autoindex") else f"auto{cols}"
            indexes[name] = (row[2], tuple(cols))
        sig[table] = {
            "columns": sorted(tuple(r)[1:] for r in conn.execute(f'PRAGMA table_info("{table}")')),
            "foreign_keys": sorted(
                tuple(r[2:]) for r in conn.execute(f'PRAGMA foreign_key_list("{table}")')
            ),
            "indexes": indexes,
        }
    sig["triggers"] = sorted(
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
    )
    return sig


def test_migrations_are_numbered_one_by_one_from_one():
    numbers = [m.number for m in migrations.MIGRATIONS]
    assert numbers == list(range(1, len(numbers) + 1))
    assert migrations.LATEST == len(numbers) >= 1
    assert all(re.fullmatch(r"m\d{4}_[a-z0-9_]+", m.name) for m in migrations.MIGRATIONS)


def test_a_new_database_is_made_at_the_latest_version_without_a_backup(tmp_path):
    backups = Backups(tmp_path / "new.sqlite3")
    conn = connect(str(tmp_path / "new.sqlite3"))
    assert init_db(conn, backup=backups) == []
    assert schema_version(conn) == migrations.LATEST
    assert backups.calls == []
    assert conn.execute("SELECT count(*) FROM dive").fetchone()[0] == 0


def test_a_log_from_before_migrations_is_backed_up_then_brought_up_to_date(tmp_path):
    path = tmp_path / "old.sqlite3"
    conn = legacy_log(path)
    backups = Backups(path)
    applied = init_db(conn, backup=backups)
    assert applied == list(range(1, migrations.LATEST + 1))
    assert backups.calls == [("pre-migration", 0)]  # taken before anything changed
    assert schema_version(conn) == migrations.LATEST
    row = conn.execute("SELECT title, buddy FROM dive WHERE fingerprint = 'x:1'").fetchone()
    assert tuple(row) == ("", "Sam")


def test_a_migrated_log_has_exactly_the_schema_of_a_new_database(tmp_path):
    old = legacy_log(tmp_path / "old.sqlite3")
    init_db(old, backup=Backups(tmp_path / "old.sqlite3"))
    new = connect(str(tmp_path / "new.sqlite3"))
    init_db(new)
    assert signature(old) == signature(new)


def test_an_up_to_date_database_is_left_alone(tmp_path):
    path = tmp_path / "db.sqlite3"
    conn = connect(str(path))
    init_db(conn)
    backups = Backups(path)
    assert init_db(conn, backup=backups) == []
    assert backups.calls == []


def test_a_database_from_newer_code_is_refused(tmp_path):
    path = tmp_path / "db.sqlite3"
    conn = connect(str(path))
    init_db(conn)
    conn.execute(f"PRAGMA user_version = {migrations.LATEST + 1}")
    backups = Backups(path)
    with pytest.raises(MigrationError, match=f"version {migrations.LATEST + 1}"):
        init_db(conn, backup=backups)
    assert backups.calls == []


def test_an_old_log_is_not_migrated_without_a_backup(tmp_path):
    conn = legacy_log(tmp_path / "old.sqlite3")
    with pytest.raises(MigrationError, match="backup"):
        init_db(conn)
    assert schema_version(conn) == 0


def _extra(monkeypatch, up, name="m9999_test_step"):
    step = migrations.Migration(number=migrations.LATEST + 1, name=name, up=up)
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, step])
    monkeypatch.setattr(migrations, "LATEST", step.number)
    return step


def test_a_failing_migration_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "db.sqlite3"
    conn = connect(str(path))
    init_db(conn)
    before = schema_version(conn)

    def up(c):
        c.execute("CREATE TABLE half_done (x)")
        raise ValueError("boom")

    _extra(monkeypatch, up)
    with pytest.raises(MigrationError, match="m9999_test_step"):
        init_db(conn, backup=Backups(path))
    assert schema_version(conn) == before
    assert (
        conn.execute("SELECT name FROM sqlite_master WHERE name = 'half_done'").fetchone() is None
    )


def test_a_migration_that_breaks_a_foreign_key_is_rolled_back(tmp_path, monkeypatch):
    path = tmp_path / "db.sqlite3"
    conn = connect(str(path))
    init_db(conn)
    before = schema_version(conn)
    _extra(
        monkeypatch,
        lambda c: c.execute(
            "INSERT INTO dive (fingerprint, start_local, trip_id) VALUES ('x:2', '2025-06-02', 999)"
        ),
    )
    with pytest.raises(MigrationError, match="foreign key"):
        init_db(conn, backup=Backups(path))
    assert schema_version(conn) == before
    assert conn.execute("SELECT count(*) FROM dive").fetchone()[0] == 0
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1  # switched back on


def test_the_app_backs_up_an_old_log_before_migrating_it(tmp_path):
    path = tmp_path / "old.sqlite3"
    legacy_log(path).close()
    backup_dir = tmp_path / "backups"
    create_app(
        {
            "TESTING": True,
            "DATABASE": str(path),
            "BACKUP_DIR": str(backup_dir),
            "NETWORK_ENABLED": False,
        }
    )
    assert [p.name.split("-")[-1] for p in backup_dir.glob("*.sqlite3")] == ["migration.sqlite3"]
    with closing(connect(str(path))) as conn:
        assert schema_version(conn) == migrations.LATEST
    backup = next(backup_dir.glob("*.sqlite3"))
    with closing(sqlite3.connect(backup)) as copy:
        assert copy.execute("PRAGMA user_version").fetchone()[0] == 0  # the log as it was


def test_schema_sql_is_what_a_new_database_is_made_from(tmp_path):
    conn = connect(str(tmp_path / "db.sqlite3"))
    init_db(conn)
    want = sqlite3.connect(":memory:")
    want.executescript(schema_sql())
    assert signature(conn) == signature(want)


def test_execute_script_runs_each_statement_and_refuses_an_unfinished_one():
    conn = sqlite3.connect(":memory:")
    migrations.execute_script(
        conn,
        "-- a comment\nCREATE TABLE t (x);\nCREATE TRIGGER t_ai AFTER INSERT ON t BEGIN\n"
        "  SELECT 1;\nEND;\nINSERT INTO t VALUES (1);\n-- trailing comment\n",
    )
    assert conn.execute("SELECT x FROM t").fetchall() == [(1,)]
    with pytest.raises(ValueError, match="unfinished"):
        migrations.execute_script(conn, "INSERT INTO t VALUES (2)")
