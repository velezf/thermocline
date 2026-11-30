"""``flask fetch-pois`` (docs/api.md, Points of interest)."""

from __future__ import annotations

import click
from flask.cli import with_appcontext

from ..db import get_db
from . import fetch
from .bbox import BboxError


@click.command("fetch-pois")
@click.option("--bbox", "raw_bbox", required=True, help="w,s,e,n in degrees")
@click.option(
    "--source",
    "sources",
    multiple=True,
    type=click.Choice(sorted(fetch.SOURCES)),
    help="Repeatable; default: all sources.",
)
@with_appcontext
def fetch_pois_command(raw_bbox: str, sources: tuple[str, ...]) -> None:
    """Fetch points of interest in BBOX from open data into the local table."""
    try:
        bbox, names = fetch.validate(raw_bbox, list(sources) or None)
    except BboxError as exc:
        raise click.BadParameter(str(exc), param_hint="--bbox") from exc
    try:
        fetched, errors = fetch.run(get_db(), bbox, names)
    except fetch.NetworkDisabled as exc:
        raise click.ClickException(str(exc)) from exc
    for name in names:
        if name in fetched:
            click.echo(f"{name}: {fetched[name]}")
        else:
            click.echo(f"{name}: error: {errors[name]}")
    if not fetched:
        raise click.ClickException("all sources failed")
