"""Backups of the app database (thermocline.backup, docs/api.md "Backups", ADR 0022)."""

import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from thermocline import create_app, libdc, migrations
from thermocline.backup import core

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "shearwater-import" / "two_dives.db"
NOON = datetime(2026, 11, 30, 12, 0, 0)


def counts(path):
    with sqlite3.connect(path) as c:
        return {
            t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in ("dive", "site", "trip")
        }


def names(folder):
    return sorted(p.name for p in Path(folder).glob("thermocline-*.sqlite3"))


def test_make_backup_copies_every_row_and_verifies(app, make_site, make_dive, tmp_path):
    site = make_site()
    make_dive(site_id=site)
    make_dive()
    dest = tmp_path / "b"
    path = core.make_backup(app.config["DATABASE"], dest, label="manual", keep=14, now=NOON)
    assert path == dest / "thermocline-20261130-120000-manual.sqlite3"
    assert counts(path) == {"dive": 2, "site": 1, "trip": 0}
    with sqlite3.connect(path) as c:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_rotation_keeps_the_newest(app, tmp_path):
    dest = tmp_path / "b"
    for h in range(5):
        core.make_backup(
            app.config["DATABASE"], dest, label="auto", keep=3, now=NOON + timedelta(hours=h)
        )
    assert names(dest) == [f"thermocline-20261130-{12 + h}0000-auto.sqlite3" for h in (2, 3, 4)]


def test_same_second_backups_do_not_overwrite(app, tmp_path):
    dest = tmp_path / "b"
    a = core.make_backup(app.config["DATABASE"], dest, label="auto", keep=14, now=NOON)
    b = core.make_backup(app.config["DATABASE"], dest, label="auto", keep=14, now=NOON)
    assert a != b and a.exists() and b.exists()


def test_backup_due(app, tmp_path):
    dest = tmp_path / "b"
    day = 24 * 3600
    assert core.backup_due(dest, day, NOON)  # no backups yet
    core.make_backup(app.config["DATABASE"], dest, label="auto", keep=14, now=NOON)
    assert not core.backup_due(dest, day, NOON + timedelta(hours=1))
    assert core.backup_due(dest, day, NOON + timedelta(hours=25))


def test_failed_verification_leaves_no_file(app, tmp_path, monkeypatch):
    real = core._row_counts
    calls = []

    def lying(conn):
        calls.append(1)
        found = real(conn)
        return found if len(calls) == 1 else {**found, "dive": found["dive"] + 1}

    monkeypatch.setattr(core, "_row_counts", lying)
    dest = tmp_path / "b"
    with pytest.raises(core.BackupError, match="row counts"):
        core.make_backup(app.config["DATABASE"], dest, label="manual", keep=14, now=NOON)
    assert names(dest) == []


def test_default_backup_dir_is_next_to_the_database(app):
    assert app.config["BACKUP_DIR"] == str(Path(app.config["DATABASE"]).parent / "backups")


def test_backup_dir_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("THERMOCLINE_BACKUP_DIR", str(tmp_path / "offsite"))
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3")})
    assert app.config["BACKUP_DIR"] == str(tmp_path / "offsite")


def test_cli_backup(app, runner, make_dive, tmp_path):
    make_dive()
    r = runner.invoke(args=["backup"])
    assert r.exit_code == 0, r.output
    made = names(app.config["BACKUP_DIR"])
    assert len(made) == 1 and made[0].endswith("-manual.sqlite3")
    assert "backed up to" in r.output and made[0] in r.output
    r = runner.invoke(args=["backup", "--dest", str(tmp_path / "usb")])
    assert r.exit_code == 0 and len(names(tmp_path / "usb")) == 1


def test_automatic_backup_on_first_request_then_not_again(tmp_path):
    app = create_app(
        {"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3"), "BACKUP_AUTO": True}
    )
    client = app.test_client()
    client.get("/healthz")
    client.get("/healthz")
    made = names(app.config["BACKUP_DIR"])
    assert len(made) == 1 and made[0].endswith("-auto.sqlite3")


def test_no_automatic_backup_when_off(app, client):
    assert app.config["BACKUP_AUTO"] is False  # tests run with TESTING
    client.get("/healthz")
    assert names(app.config["BACKUP_DIR"]) == []


HAVE_LIBDC = libdc.find_library(os.environ.get("THERMOCLINE_LIBDC"), REPO_ROOT) is not None


@pytest.mark.libdc
@pytest.mark.skipif(not HAVE_LIBDC, reason="libdivecomputer not built")
def test_import_backs_up_first(app, runner):
    r = runner.invoke(args=["import-shearwater", str(FIXTURE)])
    assert r.exit_code == 0, r.output
    made = list(Path(app.config["BACKUP_DIR"]).glob("thermocline-*-pre-import.sqlite3"))
    assert len(made) == 1
    assert counts(made[0])["dive"] == 0  # the state before the import
    assert counts(app.config["DATABASE"])["dive"] == 2


# --- check_restorable: asked by deploy/restore.sh before it replaces the server's database ---


def backed_up(app, tmp_path) -> Path:
    return core.make_backup(
        app.config["DATABASE"], tmp_path / "b", label="manual", keep=14, now=NOON
    )


def test_check_restorable_says_what_a_backup_holds(app, make_dive, tmp_path):
    make_dive()
    make_dive()
    with sqlite3.connect(app.config["DATABASE"]) as c:
        accounts = c.execute("SELECT count(*) FROM user").fetchone()[0]
    assert accounts >= 1
    found = core.check_restorable(backed_up(app, tmp_path))
    assert found == {"version": migrations.LATEST, "dives": 2, "accounts": accounts}


def test_check_restorable_reads_a_backup_in_a_folder_it_cannot_write(app, tmp_path):
    """On the server the file is root's, read by the image's user. A database in WAL mode
    (its backups are too) opens read-only only if SQLite may write beside it, unless it is
    opened as immutable."""
    with sqlite3.connect(app.config["DATABASE"]) as c:
        assert c.execute("PRAGMA journal_mode = WAL").fetchone()[0] == "wal"
    copy = backed_up(app, tmp_path)
    copy.chmod(0o444)
    copy.parent.chmod(0o555)
    try:
        assert core.check_restorable(copy)["version"] == migrations.LATEST
        assert [p.name for p in copy.parent.iterdir()] == [copy.name], "nothing written beside it"
    finally:
        copy.parent.chmod(0o755)


def test_check_restorable_accepts_an_older_database_the_app_would_migrate(app, tmp_path):
    copy = backed_up(app, tmp_path)
    with sqlite3.connect(copy) as c:
        c.execute(f"PRAGMA user_version = {migrations.LATEST - 1}")
    assert core.check_restorable(copy)["version"] == migrations.LATEST - 1


def test_check_restorable_refuses_a_database_from_newer_code(app, tmp_path):
    """The app refuses to start on one (db.init_db), so it must never be put in place."""
    copy = backed_up(app, tmp_path)
    with sqlite3.connect(copy) as c:
        c.execute(f"PRAGMA user_version = {migrations.LATEST + 1}")
    with pytest.raises(core.BackupError, match="newer than this code"):
        core.check_restorable(copy)


def test_check_restorable_refuses_a_file_that_is_not_a_database(tmp_path):
    path = tmp_path / "notes.sqlite3"
    path.write_text("not a database, just text long enough to be read as a header" * 4)
    with pytest.raises(core.BackupError, match="not a database"):
        core.check_restorable(path)


def test_check_restorable_refuses_another_program_s_database(tmp_path):
    path = tmp_path / "other.sqlite3"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE note (body TEXT)")
    with pytest.raises(core.BackupError, match="not a thermocline database"):
        core.check_restorable(path)


def test_check_restorable_refuses_a_damaged_copy(app, make_dive, tmp_path):
    for _ in range(40):
        make_dive()
    copy = backed_up(app, tmp_path)
    data = copy.read_bytes()
    copy.write_bytes(data[: len(data) // 2])  # an upload cut short
    with pytest.raises(core.BackupError):
        core.check_restorable(copy)


def test_check_restorable_does_not_create_a_missing_file(tmp_path):
    path = tmp_path / "missing.sqlite3"
    with pytest.raises(core.BackupError, match="cannot be opened"):
        core.check_restorable(path)
    assert not path.exists()
