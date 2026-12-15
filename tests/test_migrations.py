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
    sig["triggers"] = {
        name: " ".join(sql.replace("IF NOT EXISTS ", "").split())
        for name, sql in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'")
    }
    return sig


def full_legacy_log(path: Path) -> sqlite3.Connection:
    """A log from before migrations with a row in every personal table."""
    conn = connect(str(path))
    conn.executescript(resources.files(migrations).joinpath("0001_baseline.sql").read_text())
    conn.executescript(
        """
        INSERT INTO setting (key, value) VALUES ('units', 'imperial');
        INSERT INTO import_source (id, sha256, filename, importer) VALUES (1, 'h', 'f.db', 'x');
        INSERT INTO trip (id, name) VALUES (1, 'Bonaire');
        INSERT INTO site (id, name, lat, lon, wishlist, notes) VALUES (1, 'Salt Pier', 12.08, -68.28, 1, 'n');
        INSERT INTO dive (id, fingerprint, start_local, site_id, trip_id, import_source_id, title)
            VALUES (1, 'x:1', '2025-06-01T10:00', 1, 1, 1, 'First'),
                   (2, 'x:2', '2025-06-01T14:00', 1, 1, 1, 'Second');
        INSERT INTO course (id, name) VALUES (1, 'AOW');
        INSERT INTO course_dive (dive_id, course_id) VALUES (1, 1);
        INSERT INTO combination (id) VALUES (1);
        INSERT INTO combination_dive (dive_id, combination_id) VALUES (1, 1), (2, 1);
        INSERT INTO sample (dive_id, t_s, depth_m) VALUES (1, 0, 0.0), (1, 10, 5.0);
        INSERT INTO raw_log (dive_id, format, data) VALUES (1, 'x', X'00');
        INSERT INTO conditions_snapshot (dive_id, sst_c) VALUES (1, 27.5);
        INSERT INTO photo (id, dive_id, path) VALUES (1, 1, 'p.jpg');
        PRAGMA user_version = 0;
        """
    )
    conn.commit()
    return conn


# Every table holding a person's rows (ADR 0055), listed here rather than taken from the
# migration, so a table the migration forgot fails this test.
PERSONAL = (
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
            "INSERT INTO dive (user_id, fingerprint, start_local) VALUES (999, 'x:2', '2025-06-02')"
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


def test_an_existing_log_becomes_account_1_an_admin(tmp_path):
    """Migration 2 (ADR 0055): every personal row goes to account 1, nothing is lost."""
    path = tmp_path / "old.sqlite3"
    conn = full_legacy_log(path)
    before = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in PERSONAL}
    init_db(conn, backup=Backups(path))
    account = conn.execute("SELECT id, name, is_admin, disabled_at FROM user").fetchall()
    assert [tuple(r) for r in account] == [(1, "Owner", 1, None)]
    for table in PERSONAL:
        owners = conn.execute(f"SELECT DISTINCT user_id FROM {table}").fetchall()
        assert [r[0] for r in owners] == [1], table
        assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == before[table], table
    dive = conn.execute("SELECT title, trip_id, site_id FROM dive WHERE id = 1").fetchone()
    assert tuple(dive) == ("First", 1, 1)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_a_fully_used_log_migrates_to_exactly_the_schema_of_a_new_database(tmp_path):
    old = full_legacy_log(tmp_path / "old.sqlite3")
    init_db(old, backup=Backups(tmp_path / "old.sqlite3"))
    new = connect(str(tmp_path / "new.sqlite3"))
    init_db(new)
    assert signature(old) == signature(new)


def test_dives_from_before_buddies_are_open_to_buddies_without_their_journals(tmp_path):
    """Migration 6 (ADR 0065): the same default as a new dive's; the journal stays its owner's."""
    path = tmp_path / "old.sqlite3"
    conn = full_legacy_log(path)
    init_db(conn, backup=Backups(path))
    rows = conn.execute("SELECT DISTINCT audience, notes_shared FROM dive").fetchall()
    assert [tuple(r) for r in rows] == [("buddies", 0)]


def test_trips_from_before_are_open_to_buddies_without_their_journals(tmp_path):
    """Migration 8 (ADR 0067), as migration 6 did for dives."""
    path = tmp_path / "old.sqlite3"
    conn = full_legacy_log(path)
    init_db(conn, backup=Backups(path))
    rows = conn.execute("SELECT audience, notes_shared FROM trip").fetchall()
    assert [tuple(r) for r in rows] == [("buddies", 0)]


def test_existing_sites_become_shared_sites_of_account_1_with_its_notes(tmp_path):
    """Migration 3 (ADR 0055): the wishlist flag and notes move to account 1's site_note."""
    path = tmp_path / "old.sqlite3"
    conn = full_legacy_log(path)
    conn.execute(
        "INSERT INTO site (id, name, lat, lon, wishlist, notes) VALUES (2, 'Plain', 13, -69, 0, '')"
    )
    conn.commit()
    init_db(conn, backup=Backups(path))
    sites = conn.execute("SELECT id, name, created_by, visibility FROM site ORDER BY id").fetchall()
    assert [tuple(r) for r in sites] == [(1, "Salt Pier", 1, "shared"), (2, "Plain", 1, "shared")]
    notes = conn.execute("SELECT user_id, site_id, wishlist, notes FROM site_note").fetchall()
    assert [tuple(r) for r in notes] == [(1, 1, 1, "n")]  # only sites that had a flag or notes
    columns = {r[1] for r in conn.execute("PRAGMA table_info(site)")}
    assert not {"wishlist", "notes"} & columns
