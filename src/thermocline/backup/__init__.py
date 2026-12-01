"""Backups of the app database (docs/api.md "Backups", ADR 0022).

Three triggers: ``flask backup`` (manual), once a day while the app serves requests
(automatic, off under testing), and before every import (``app.extensions["backup"]``,
called by thermocline.importers). Backups live in ``BACKUP_DIR``: by default a ``backups``
folder next to the database, or ``THERMOCLINE_BACKUP_DIR``. The Data page (``/data``) lists
them and downloads a fresh verified copy (``routes``, ADR 0034).
"""

from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path

import click
from flask import Flask, current_app
from flask.cli import with_appcontext

from .core import BackupError, backup_due, list_backups, make_backup
from .routes import bp

__all__ = ["BackupError", "backup_due", "init_app", "list_backups", "make_backup"]

DEFAULT_KEEP = 14
DEFAULT_INTERVAL_S = 24 * 3600
RECHECK_S = 3600  # how often a request may look at the backup folder


def backup_now(app: Flask, label: str, dest: str | Path | None = None) -> Path:
    cfg = app.config
    return make_backup(
        cfg["DATABASE"], dest or cfg["BACKUP_DIR"], label=label, keep=cfg["BACKUP_KEEP"]
    )


@click.command("backup")
@click.option(
    "--dest",
    type=click.Path(file_okay=False, path_type=Path),
    help="Folder to write to instead of BACKUP_DIR (e.g. an external drive).",
)
@with_appcontext
def backup_command(dest: Path | None) -> None:
    """Back up the app database now (verified copy; the newest BACKUP_KEEP are kept)."""
    try:
        path = backup_now(current_app._get_current_object(), "manual", dest)
    except BackupError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"backed up to {path}")


def _install_auto(app: Flask) -> None:
    next_check = {"at": 0.0}

    @app.before_request
    def _auto_backup():
        now = time.time()
        if now < next_check["at"]:
            return
        next_check["at"] = now + min(app.config["BACKUP_INTERVAL_S"], RECHECK_S)
        try:
            if backup_due(
                app.config["BACKUP_DIR"], app.config["BACKUP_INTERVAL_S"], datetime.now()
            ):
                path = backup_now(app, "auto")
                app.logger.info("automatic backup: %s", path)
        except Exception:  # a failed backup must be visible, never break the page
            app.logger.exception("automatic backup failed")


def init_app(app: Flask) -> None:
    db_dir = Path(app.config["DATABASE"]).parent
    app.config.setdefault(
        "BACKUP_DIR", os.environ.get("THERMOCLINE_BACKUP_DIR") or str(db_dir / "backups")
    )
    app.config.setdefault("BACKUP_KEEP", DEFAULT_KEEP)
    app.config.setdefault("BACKUP_INTERVAL_S", DEFAULT_INTERVAL_S)
    app.config.setdefault("BACKUP_AUTO", not app.testing)
    app.extensions["backup"] = lambda label: backup_now(app, label)
    app.register_blueprint(bp)
    app.cli.add_command(backup_command)
    if app.config["BACKUP_AUTO"]:
        _install_auto(app)
