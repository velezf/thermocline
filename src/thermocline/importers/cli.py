"""CLI commands and upload page for importing dives (docs/api.md "Import")."""

from __future__ import annotations

import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import click
from flask import Blueprint, Flask, current_app, redirect, render_template, request
from flask.cli import with_appcontext

from .. import libdc
from ..auth import cli_owner, current_owner
from ..db import get_db
from . import sandbox
from .errors import NotAnExport
from .reading import GARMIN
from .sandbox import ImportWorkerFailed, reader_from_config
from .service import ImportResult, import_dives

bp = Blueprint("importers", __name__)

MAX_UPLOAD_MB = 128  # MAX_CONTENT_LENGTH unless the config sets one (docs/api.md "Import")


@dataclass
class Imported:
    """What importing one or more files did. A file that failed doesn't stop the others."""

    results: list[ImportResult] = field(default_factory=list)
    failed: list[tuple[str, int]] = field(default_factory=list)  # (message, HTTP status)

    @property
    def added(self) -> int:
        return sum(r.added for r in self.results)

    @property
    def already(self) -> int:
        return sum(r.already for r in self.results)

    @property
    def needs_site(self) -> bool:
        return any(r.needs_site for r in self.results)

    @property
    def left_out(self) -> list[str]:
        """Garmin files left out of a .zip. (A Shearwater export's skipped dives go to the log.)"""
        return [str(s) for r in self.results if r.importer == GARMIN for s in r.skipped]

    def summary(self) -> str:
        return f"added {self.added}, already had {self.already}"


def run_imports(files: Iterable[tuple[Path, str]], *, owner: int) -> Imported:
    """Import each (path, its name) into ``owner``'s log (needs an app context).

    Backs the database up first, once, when thermocline.backup is loaded (ADR 0022). A failed
    backup is logged, not fatal: each file is one transaction and never changes a dive that is
    already stored (ADR 0005). Each file is read by its own locked-down worker process
    (ADR 0059).
    """
    backup = current_app.extensions.get("backup")
    if backup is not None:
        try:
            backup("pre-import")
        except Exception:  # never blocks the import (docstring)
            current_app.logger.warning("pre-import backup failed; importing anyway", exc_info=True)
    read = reader_from_config(current_app.config)
    files = list(files)
    done = Imported()
    for path, name in files:
        try:
            result = import_dives(get_db(), path, owner=owner, filename=name, read=read)
        except NotAnExport as exc:
            done.failed.append((str(exc), 400))
        except libdc.LibDCUnavailable as exc:
            done.failed.append((str(exc), 503))
            break  # no file can be read without it
        except ImportWorkerFailed as exc:
            current_app.logger.warning("import reader failed: %s %s", exc, exc.detail)
            message = f"{name}: {exc}" if len(files) > 1 else str(exc)
            done.failed.append((message, exc.status))
            if exc.status == 503:
                break  # nor without the sandbox
        else:
            done.results.append(result)
            for skipped in result.skipped:
                current_app.logger.warning("import skipped %s", skipped)
    return done


def _import_paths(paths: Iterable[Path], user_id: int | None) -> None:
    done = run_imports([(path, path.name) for path in paths], owner=cli_owner(user_id))
    for result in done.results:
        for skipped in result.skipped:
            click.echo(f"skipped {skipped}", err=True)
    if done.results:
        click.echo(done.summary())
    if done.failed:
        raise click.ClickException("\n".join(message for message, _ in done.failed))


FILE = click.Path(exists=True, dir_okay=False, path_type=Path)
USER = click.option(
    "--user", "user_id", type=int, help="The account to import into (flask users list)."
)


@click.command("import-dives")
@click.argument("paths", type=FILE, nargs=-1, required=True)
@USER
@with_appcontext
def import_dives_command(paths: tuple[Path, ...], user_id: int | None) -> None:
    """Import dives: Shearwater Cloud exports, Garmin .fit files, or .zip files of those."""
    _import_paths(paths, user_id)


@click.command("import-shearwater")
@click.argument("path", type=FILE)
@USER
@with_appcontext
def import_shearwater_command(path: Path, user_id: int | None) -> None:
    """Import a Shearwater Cloud "export whole database" file."""
    _import_paths([path], user_id)


def _page(errors: Sequence[str] = (), status: int = 200, done: Imported | None = None):
    return render_template("importers/import.html", errors=errors, done=done), status


@bp.get("/import")
def import_page():
    return _page()


@bp.post("/import")
def import_upload():
    uploads = [u for u in request.files.getlist("file") if u.filename]
    if not uploads:
        return _page(["Choose a Shearwater Cloud export or Garmin dive files to import."], 400)
    with tempfile.TemporaryDirectory(prefix="thermocline-import-") as tmp:
        files = []
        for i, upload in enumerate(uploads):
            # Keep the name the user knows (it's only recorded and shown, never used as a path).
            name = upload.filename.replace("\\", "/").rsplit("/", 1)[-1] or "upload"
            saved = Path(tmp) / f"upload-{i}"
            upload.save(saved)
            files.append((saved, name))
        done = run_imports(files, owner=current_owner())
    errors = [message for message, _ in done.failed] + done.left_out
    if not errors:
        return redirect("/inbox" if done.needs_site else "/")
    if done.added or done.already:
        return _page(errors, done=done)
    return _page(errors, done.failed[0][1])


@bp.errorhandler(413)
def upload_too_large(_exc):
    limit = current_app.config.get("MAX_CONTENT_LENGTH") or 0
    size = f"{limit / 2**20:g} MB" if limit >= 2**20 else f"{limit / 2**10:g} KB"
    return _page([f"That upload is too large to import (the limit is {size})."], 413)


def init_app(app: Flask) -> None:
    for key, value in sandbox.DEFAULTS.items():
        app.config.setdefault(key, value)
    if app.config.get("MAX_CONTENT_LENGTH") is None:
        app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 2**20
    app.register_blueprint(bp)
    app.cli.add_command(import_dives_command)
    app.cli.add_command(import_shearwater_command)
