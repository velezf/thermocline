"""``flask fetch-pois`` (docs/api.md, Points of interest)."""

from __future__ import annotations

import click
from flask.cli import with_appcontext

from ..db import get_db
from . import fetch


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
    except fetch.InvalidRequest as exc:
        raise click.BadParameter(str(exc), param_hint="--bbox") from exc
    try:
        fetched, errors, notes = fetch.run(get_db(), bbox, names)
    except fetch.NetworkDisabled as exc:
        raise click.ClickException(str(exc)) from exc
    for name in names:
        if name in fetched:
            note = notes.get(name) or {}
            extra = []
            if note.get("remaining") is not None:
                per = {"day": " today", "month": " this month"}.get(note.get("period"), "")
                extra.append(f"{note['remaining']} of {note.get('limit')} requests left{per}")
            if note.get("capped"):
                extra.append("more sites than one fetch brings; use a smaller bbox for the rest")
            click.echo(f"{name}: {fetched[name]}" + (f" ({'; '.join(extra)})" if extra else ""))
        else:
            click.echo(f"{name}: error: {errors[name]}")
    if not fetched:
        raise click.ClickException("all sources failed")
