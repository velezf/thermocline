"""Verified, rotated copies of the app database (ADR 0022). No Flask here.

A backup is ``thermocline-<YYYYmmdd-HHMMSS>-<label>.sqlite3`` in a folder. It is made with
SQLite's online backup API (consistent even while the app writes), then checked: the copy
must pass ``PRAGMA integrity_check`` and hold as many rows per table as the source, or it
is deleted and :class:`BackupError` raised. Only the newest ``keep`` files are kept.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

GLOB = "thermocline-*.sqlite3"
NAME_RE = re.compile(r"^thermocline-(\d{8}-\d{6})-([a-z-]+)(?:-\d+)?\.sqlite3$")


class BackupError(Exception):
    """A backup could not be made or did not verify."""


def _row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    return {t: conn.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}


def list_backups(dest_dir: str | Path) -> list[Path]:
    """Backups in ``dest_dir``, newest first (by the time in the name)."""
    found = [p for p in Path(dest_dir).glob(GLOB) if NAME_RE.match(p.name)]
    return sorted(found, key=lambda p: (NAME_RE.match(p.name).group(1), p.name), reverse=True)


def _taken_at(path: Path) -> datetime:
    return datetime.strptime(NAME_RE.match(path.name).group(1), "%Y%m%d-%H%M%S")


def describe(path: Path) -> dict:
    """``{"taken_at", "label", "size"}`` of a backup file, read from its name and size."""
    return {
        "taken_at": _taken_at(path),
        "label": NAME_RE.match(path.name).group(2),
        "size": path.stat().st_size,
    }


def backup_due(dest_dir: str | Path, interval_s: float, now: datetime) -> bool:
    newest = list_backups(dest_dir)
    return not newest or (now - _taken_at(newest[0])).total_seconds() >= interval_s


def _free_path(dest: Path, stem: str) -> Path:
    path = dest / f"{stem}.sqlite3"
    n = 2
    while path.exists():
        path = dest / f"{stem}-{n}.sqlite3"
        n += 1
    return path


def make_backup(
    db_path: str | Path,
    dest_dir: str | Path,
    *,
    label: str,
    keep: int,
    now: datetime | None = None,
) -> Path:
    """Copy ``db_path`` into ``dest_dir``, verify the copy, rotate; returns its path."""
    now = now or datetime.now()
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    path = _free_path(dest, f"thermocline-{now:%Y%m%d-%H%M%S}-{label}")
    try:
        with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(path)) as dst:
            src.backup(dst)
            expected = _row_counts(src)
        with closing(sqlite3.connect(path)) as copy:
            check = copy.execute("PRAGMA integrity_check").fetchone()[0]
            got = _row_counts(copy)
        if check != "ok":
            raise BackupError(f"integrity check of {path.name} said {check!r}")
        if got != expected:
            raise BackupError(f"row counts of {path.name} differ from the database")
    except BaseException as exc:
        path.unlink(missing_ok=True)
        if isinstance(exc, sqlite3.Error):
            raise BackupError(f"backup to {path} failed: {exc}") from exc
        raise
    for old in list_backups(dest)[max(keep, 1) :]:
        old.unlink(missing_ok=True)
    return path


def check_restorable(path: str | Path) -> dict:
    """What the whole-database backup at ``path`` holds: ``{"version", "dives", "accounts"}``.

    Raises :class:`BackupError` unless the app could start on it: a SQLite file that passes
    ``PRAGMA integrity_check``, holds thermocline's tables, and is at a schema version this
    code knows (``db.init_db`` migrates an older one and refuses a newer one). deploy/restore.sh
    asks this before it replaces the server's database.

    The file is opened as immutable: it is a copy nobody else writes, and SQLite then writes
    nothing beside it, so its folder may be read-only (a copy in WAL mode opens no other way).
    """
    from .. import migrations

    path = Path(path)
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    except sqlite3.Error as exc:
        raise BackupError(f"{path.name} cannot be opened: {exc}") from exc
    try:
        with closing(conn):
            check = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if check != "ok":
                raise BackupError(f"integrity check of {path.name} said {check!r}")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            tables = {
                r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            if "dive" not in tables:
                raise BackupError(f"{path.name} is not a thermocline database: no dive table")
            dives = conn.execute("SELECT count(*) FROM dive").fetchone()[0]
            # Accounts came with migration 2; an older log has none yet.
            accounts = (
                conn.execute("SELECT count(*) FROM user").fetchone()[0] if "user" in tables else 0
            )
    except sqlite3.Error as exc:
        raise BackupError(f"{path.name} is not a database the app can read: {exc}") from exc
    if version > migrations.LATEST:
        raise BackupError(
            f"{path.name} is at version {version}, newer than this code "
            f"(version {migrations.LATEST}); deploy the newer code first"
        )
    return {"version": version, "dives": dives, "accounts": accounts}


# Tables of a person's own rows (ADR 0055). Deleting another owner's dives takes their
# samples, raw logs, conditions, course and combination memberships and photos with them.
OWNED_TABLES = (
    "dive",
    "trip",
    "course",
    "combination",
    "import_source",
    "setting",
    "photo",
    "site_note",
    "passkey",
)
# Sign-in records are the server's (ADR 0056); none of them goes into anyone's copy.
SERVER_TABLES = ("session", "auth_challenge", "invite", "auth_event")


def make_personal_copy(
    db_path: str | Path, dest_dir: str | Path, owner: int, *, label: str
) -> Path:
    """A verified copy of ``owner``'s data alone ("my data", ADR 0055); returns its path.

    The copy starts as a verified backup, then loses the server's sign-in records (sessions,
    links, challenges, the audit log), every other account's rows, every site
    that is not the owner's (created, dived or noted by them), who added the shared sites it
    keeps (ADR 0055: never shown), and every point of interest its sites don't link to. It
    is rebuilt with VACUUM, so nothing deleted lingers in its free pages, and checked again.
    """
    path = make_backup(db_path, dest_dir, label=label, keep=1_000_000)
    try:
        with closing(sqlite3.connect(path)) as copy:
            copy.execute("PRAGMA foreign_keys = ON")
            # Buddies are other accounts (ADR 0057): the copy names none of them.
            copy.execute("DELETE FROM buddy")
            for table in SERVER_TABLES:
                copy.execute(f"DELETE FROM {table}")
            for table in OWNED_TABLES:
                copy.execute(f"DELETE FROM {table} WHERE user_id <> ?", (owner,))
            copy.execute(
                "DELETE FROM site WHERE created_by IS NOT ? "
                "AND id NOT IN (SELECT site_id FROM dive WHERE site_id IS NOT NULL) "
                "AND id NOT IN (SELECT site_id FROM site_note)",
                (owner,),
            )
            copy.execute("UPDATE site SET created_by = NULL WHERE created_by IS NOT ?", (owner,))
            copy.execute("DELETE FROM user WHERE id <> ?", (owner,))
            copy.execute(
                "DELETE FROM poi WHERE id NOT IN (SELECT poi_id FROM site WHERE poi_id IS NOT NULL)"
            )
            copy.commit()
            copy.execute("VACUUM")
            check = copy.execute("PRAGMA integrity_check").fetchone()[0]
            broken = copy.execute("PRAGMA foreign_key_check").fetchall()
        if check != "ok" or broken:
            raise BackupError(f"the copy of account {owner}'s data did not verify")
    except BaseException as exc:
        path.unlink(missing_ok=True)
        if isinstance(exc, sqlite3.Error):
            raise BackupError(f"copying account {owner}'s data failed: {exc}") from exc
        raise
    return path
