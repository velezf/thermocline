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
