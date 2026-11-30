"""Export the whole log as Subsurface XML (docs/api.md "Export", ADR 0023)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click
from flask import Blueprint, Flask, Response
from flask.cli import with_appcontext

from ..db import get_db
from .subsurface import build_ssrf

bp = Blueprint("export", __name__)


@bp.get("/export/subsurface.ssrf")
def subsurface_download():
    doc, _ = build_ssrf(get_db())
    name = f"thermocline-{date.today().isoformat()}.ssrf"
    return Response(
        doc,
        mimetype="application/xml",
        headers={"Content-Disposition": f"attachment; filename={name}"},
    )


@click.command("export-subsurface")
@click.argument("path", type=click.Path(dir_okay=False, writable=True, path_type=Path))
@with_appcontext
def export_subsurface_command(path: Path) -> None:
    """Write the whole log (sites, trips, dives, samples) as Subsurface XML to PATH."""
    doc, n = build_ssrf(get_db())
    path.write_bytes(doc)
    click.echo(f"exported {n} dives to {path}")


def init_app(app: Flask) -> None:
    app.register_blueprint(bp)
    app.cli.add_command(export_subsurface_command)
