"""CLI command and upload page for the Shearwater Cloud import (docs/api.md "Import")."""

from __future__ import annotations

import tempfile
from pathlib import Path

import click
from flask import Blueprint, Flask, current_app, redirect, render_template, request
from flask.cli import with_appcontext

from .. import libdc
from ..auth import cli_owner, current_owner
from ..db import get_db
from . import sandbox
from .sandbox import ImportWorkerFailed, reader_from_config
from .service import ImportResult, import_shearwater_cloud
from .shearwater import NotShearwaterCloudDB

bp = Blueprint("importers", __name__)

MAX_UPLOAD_MB = 128  # MAX_CONTENT_LENGTH unless the config sets one (docs/api.md "Import")


def run_import(path: str | Path, filename: str | None = None, *, owner: int) -> ImportResult:
    """Import one export into ``owner``'s log (needs an app context).

    Backs the database up first when thermocline.backup is loaded (ADR 0022). A failed
    backup is logged, not fatal: the import is one transaction and never changes a dive
    that is already stored (ADR 0005). The file is read by a locked-down worker process
    (ADR 0059); ``ImportWorkerFailed`` is logged here with its detail, then raised.
    """
    backup = current_app.extensions.get("backup")
    if backup is not None:
        try:
            backup("pre-import")
        except Exception:  # never blocks the import (docstring)
            current_app.logger.warning("pre-import backup failed; importing anyway", exc_info=True)
    try:
        result = import_shearwater_cloud(
            get_db(),
            path,
            owner=owner,
            filename=filename,
            read=reader_from_config(current_app.config),
        )
    except ImportWorkerFailed as exc:
        current_app.logger.warning("import reader failed: %s %s", exc, exc.detail)
        raise
    for skipped in result.skipped:
        current_app.logger.warning("Shearwater import skipped %s", skipped)
    return result


@click.command("import-shearwater")
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--user", "user_id", type=int, help="The account to import into (flask users list).")
@with_appcontext
def import_shearwater_command(path: Path, user_id: int | None) -> None:
    """Import a Shearwater Cloud "export whole database" file."""
    owner = cli_owner(user_id)
    try:
        result = run_import(path, owner=owner)
    except (NotShearwaterCloudDB, libdc.LibDCUnavailable, ImportWorkerFailed) as exc:
        raise click.ClickException(str(exc)) from exc
    for skipped in result.skipped:
        click.echo(f"skipped {skipped}", err=True)
    click.echo(result.summary())


def _page(error: str | None = None, status: int = 200):
    return render_template("importers/import.html", error=error), status


@bp.get("/import")
def import_page():
    return _page()


@bp.post("/import")
def import_upload():
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return _page("Choose a Shearwater Cloud database export to import.", 400)
    # Keep the name the user knows (it's only recorded, never used as a path).
    filename = upload.filename.replace("\\", "/").rsplit("/", 1)[-1] or "upload.db"
    with tempfile.TemporaryDirectory(prefix="thermocline-import-") as tmp:
        saved = Path(tmp) / "upload.db"
        upload.save(saved)
        try:
            result = run_import(saved, filename, owner=current_owner())
        except NotShearwaterCloudDB as exc:
            return _page(str(exc), 400)
        except libdc.LibDCUnavailable as exc:
            return _page(str(exc), 503)
        except ImportWorkerFailed as exc:
            return _page(str(exc), exc.status)
    return redirect("/inbox" if result.needs_site else "/")


@bp.errorhandler(413)
def upload_too_large(_exc):
    limit = current_app.config.get("MAX_CONTENT_LENGTH") or 0
    size = f"{limit / 2**20:g} MB" if limit >= 2**20 else f"{limit / 2**10:g} KB"
    return _page(f"That file is too large to import (the limit is {size}).", 413)


def init_app(app: Flask) -> None:
    for key, value in sandbox.DEFAULTS.items():
        app.config.setdefault(key, value)
    if app.config.get("MAX_CONTENT_LENGTH") is None:
        app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 2**20
    app.register_blueprint(bp)
    app.cli.add_command(import_shearwater_command)
