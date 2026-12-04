"""``flask capture-conditions``: snapshots for dives that have a site but none yet.

An operator command: it fills every account's dives, each snapshot belonging to the dive's
owner (ADR 0055).
"""

from __future__ import annotations

import sqlite3
import time

import click
from flask import current_app
from flask.cli import with_appcontext

from ..db import get_db
from .store import MEASUREMENTS, capture, dive_place


@click.command("capture-conditions")
@click.option(
    "--missing",
    is_flag=True,
    help="Dives with a site and no snapshot (the only mode; accepted for clarity).",
)
@with_appcontext
def capture_conditions_command(missing: bool) -> None:
    """Capture ocean conditions for dives that have a site but no snapshot yet."""
    app = current_app._get_current_object()
    if not app.config["NETWORK_ENABLED"]:
        raise click.ClickException("network disabled")
    conn = get_db()
    ids = [
        (r["user_id"], r["id"])
        for r in conn.execute(
            "SELECT d.user_id, d.id FROM dive d "
            "LEFT JOIN conditions_snapshot c ON c.dive_id = d.id "
            "WHERE d.site_id IS NOT NULL AND c.dive_id IS NULL "
            "ORDER BY d.start_local"
        )
    ]
    delay = float(app.config.get("OCEAN_CAPTURE_DELAY_S", 1.0))
    captured = failed = 0
    for n, (owner, dive_id) in enumerate(ids):
        if n and delay > 0:
            time.sleep(delay)
        place = dive_place(conn, owner, dive_id)
        try:
            snap = capture(app, conn, place)
        except (sqlite3.Error, ValueError, TypeError, KeyError) as exc:  # keep looping
            failed += 1
            click.echo(f"dive {dive_id}: failed ({exc})")
            continue
        captured += 1
        have = sum(snap[c] is not None for c in MEASUREMENTS)
        click.echo(
            f"dive {dive_id} {place['start_local'][:10]} {place['site_name']}: "
            f"{have}/{len(MEASUREMENTS)} values"
        )
    click.echo(f"captured {captured}, failed {failed}, of {len(ids)} dives without a snapshot")
