"""conditions_snapshot storage (the only table this package writes) and capture glue."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime

import requests
from flask import Flask

from .conditions import compute_conditions

MEASUREMENTS = (
    "sst_c", "current_speed_ms", "current_dir_deg", "chlorophyll_mg_m3", "kd490_per_m",
    "wave_height_m", "moon_phase", "moon_illumination", "dhw_c_weeks", "bleaching_alert",
)
USER_AGENT = "thermocline/0.1 (private dive log; ocean conditions)"


def http_session(app: Flask):
    """The injectable HTTP session: ``OCEAN_HTTP_SESSION`` if set, else one shared
    ``requests.Session`` per app."""
    injected = app.config.get("OCEAN_HTTP_SESSION")
    if injected is not None:
        return injected
    session = app.extensions.get("ocean_session")
    if session is None:
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT
        app.extensions["ocean_session"] = session
    return session


def request_delay(app: Flask) -> float:
    return float(app.config.get("OCEAN_REQUEST_DELAY_S", 0.25))


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def row_to_conditions(row: sqlite3.Row) -> dict:
    """``Conditions`` (docs/api.md): the snapshot columns with ``sources`` decoded."""
    out = {"dive_id": row["dive_id"], "captured_at": row["captured_at"]}
    out.update({col: row[col] for col in MEASUREMENTS})
    out["sources"] = json.loads(row["sources_json"] or "{}")
    return out


def load_snapshot(conn: sqlite3.Connection, dive_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM conditions_snapshot WHERE dive_id = ?", (dive_id,)
    ).fetchone()
    return None if row is None else row_to_conditions(row)


def save_snapshot(conn: sqlite3.Connection, dive_id: int, cond: dict) -> dict:
    """Insert or replace the dive's snapshot; returns it as stored."""
    cols = ("dive_id", "captured_at", *MEASUREMENTS, "sources_json")
    values = (
        dive_id, utc_now(), *(cond[c] for c in MEASUREMENTS), json.dumps(cond["sources"])
    )
    conn.execute(
        f"INSERT OR REPLACE INTO conditions_snapshot ({', '.join(cols)}) "
        f"VALUES ({', '.join('?' * len(cols))})",
        values,
    )
    conn.commit()
    return load_snapshot(conn, dive_id)


def dive_place(conn: sqlite3.Connection, dive_id: int) -> sqlite3.Row | None:
    """The dive's id, start time and site position (lat/lon null without a site)."""
    return conn.execute(
        "SELECT d.id, d.start_local, s.lat, s.lon, s.name AS site_name "
        "FROM dive d LEFT JOIN site s ON s.id = d.site_id WHERE d.id = ?",
        (dive_id,),
    ).fetchone()


def dive_instant(start_local: str) -> tuple[date, datetime | None]:
    """The dive's date and (naive, treated as UTC) start instant."""
    try:
        when = datetime.fromisoformat(start_local)
    except ValueError:
        return date.fromisoformat(start_local[:10]), None
    return when.date(), when.replace(tzinfo=None)


def capture(app: Flask, conn: sqlite3.Connection, place: sqlite3.Row) -> dict:
    """Compute and store the snapshot for one dive row from ``dive_place``."""
    day, when = dive_instant(place["start_local"])
    cond = compute_conditions(
        place["lat"], place["lon"], day,
        when=when, session=http_session(app), delay=request_delay(app),
    )
    return save_snapshot(conn, place["id"], cond)
