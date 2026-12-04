"""The outlook for one site: stored exposure, the forecast sources, the yardstick from the diver's
logged dives, and a short-lived cache per site and diver (ADR 0050). ``site_exposure`` is the only table
this package writes."""

from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
from datetime import UTC, datetime

from flask import Flask

from ..ocean import particles
from ..ocean.erddap import OceanDataError
from ..ocean.store import copernicus_login, http_session
from . import exposure, forecast

CACHE_S = 3 * 3600  # an answer is kept this long per site ("OUTLOOK_CACHE_S")
RETRY_S = 600  # ... or this long when a source failed ("OUTLOOK_RETRY_S")
NO_LOGIN = "no Copernicus Marine login (COPERNICUSMARINE_SERVICE_* in .env)"


def utc_now() -> datetime:
    return datetime.now(UTC)


class OutlookCache:
    """Answers per key until they expire; a lock per key keeps two requests for one site from
    fetching twice without making other sites wait."""

    def __init__(self):
        self._items: dict[tuple, tuple[float, dict]] = {}
        self._locks: dict[tuple, threading.Lock] = {}
        self._guard = threading.Lock()

    def _fresh(self, key):
        hit = self._items.get(key)
        return hit[1] if hit and hit[0] > time.monotonic() else None

    def get(self, key: tuple, compute) -> dict:
        """``compute()`` returns ``(payload, seconds to keep it)``."""
        with self._guard:
            if (hit := self._fresh(key)) is not None:
                return hit
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            with self._guard:
                if (hit := self._fresh(key)) is not None:
                    return hit
            payload, keep = compute()
            with self._guard:
                now = time.monotonic()
                self._items = {k: v for k, v in self._items.items() if v[0] > now}
                self._items[key] = (now + keep, payload)
                self._locks.pop(key, None)
            return payload

    def clear(self) -> None:
        with self._guard:
            self._items.clear()


def clear_cache(app: Flask) -> None:
    app.extensions["outlook_cache"].clear()


# --- exposure, stored per site ---------------------------------------------------------------


def _distance_m(lat1, lon1, lat2, lon2) -> float:
    north = (lat2 - lat1) * exposure.M_PER_DEG
    east = (lon2 - lon1) * exposure.M_PER_DEG * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(east, north)


def _stale(row: sqlite3.Row, site: sqlite3.Row) -> bool:
    """Moved since, or its kind now says otherwise about being a spring or quarry."""
    moved = _distance_m(row["lat"], row["lon"], site["lat"], site["lon"]) > exposure.MOVED_M
    by_kind = row["source"].startswith(exposure.KIND_SOURCE)
    return moved or by_kind != (site["kind"] in exposure.INLAND_KINDS)


def _exposure_out(row: sqlite3.Row, lat: float) -> dict:
    fetch = json.loads(row["fetch_m_json"])
    inland = bool(row["inland"])
    return {
        "text": exposure.INLAND_TEXT if inland else exposure.describe(fetch, lat),
        "inland": inland,
        "fetch_m": fetch,
        "bearing_step_deg": exposure.BEARING_STEP_DEG,
        "computed_at": row["computed_at"],
        "source": row["source"],
    }


def site_exposure(app: Flask, conn: sqlite3.Connection, site: sqlite3.Row):
    """``(exposure, None)`` from the table, worked out and stored when missing or stale, or
    ``(None, reason)`` when it cannot be had."""
    row = conn.execute("SELECT * FROM site_exposure WHERE site_id = ?", (site["id"],)).fetchone()
    if row is None or _stale(row, site):
        get_tile = exposure.tile_reader(http_session(app))
        try:
            result = exposure.compute(site["lat"], site["lon"], site["kind"], get_tile)
        except OceanDataError as exc:
            return None, exc.reason
        conn.execute(
            "INSERT OR REPLACE INTO site_exposure (site_id, lat, lon, inland, fetch_m_json, "
            "computed_at, source) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                site["id"], site["lat"], site["lon"], int(result["inland"]),
                json.dumps(result["fetch_m"]), forecast.iso(utc_now()), result["source"],
            ),
        )  # fmt: skip
        conn.commit()
        row = conn.execute(
            "SELECT * FROM site_exposure WHERE site_id = ?", (site["id"],)
        ).fetchone()
    return _exposure_out(row, site["lat"]), None


def yardstick(conn: sqlite3.Connection, owner: int) -> dict:
    """The largest wave height and current in ``owner``'s conditions snapshots (or None)."""
    row = conn.execute(
        "SELECT MAX(wave_height_m), MAX(current_speed_ms) FROM conditions_snapshot "
        "WHERE user_id = ?",
        (owner,),
    ).fetchone()
    return {"wave_height_m": row[0], "current_speed_ms": row[1]}


# --- the outlook -------------------------------------------------------------------------------


def cmems_series_reader(app: Flask):
    """Reads Copernicus currents over an area and time range with the login; None without."""
    login = copernicus_login(app)
    if login is None:
        return None
    opener = app.config.get("OUTLOOK_CMEMS_SERIES") or forecast.open_cmems_range
    user, password = login

    def read(src, bbox, start, end):
        return opener(src, bbox, start, end, username=user, password=password)

    return read


def _forecast_series(
    app: Flask, lat, lon, windows, sources: dict, missing: list
) -> tuple[dict, bool]:
    """Wind, waves and current over the windows; fills ``sources`` and ``missing`` and says
    whether a source failed (a missing login is not a failure)."""
    start, end = windows[0].start, windows[-1].end
    series: dict = {}
    failed = False

    def miss(key, dataset, reason, url=None, failure=True):
        nonlocal failed
        series[key] = None
        sources[key] = {"dataset": dataset, "reason": reason, "url": url}
        missing.append(key)
        failed = failed or failure

    session = http_session(app)
    for src in (forecast.WIND, forecast.WAVES):
        try:
            series[src.key], sources[src.key] = forecast.read_series(session, src, lat, lon, start)
        except OceanDataError as exc:
            miss(src.key, src.grid.dataset, exc.reason, exc.url)

    read_range = cmems_series_reader(app)
    dataset = particles.CURRENTS.dataset
    if read_range is None:
        miss("current", dataset, NO_LOGIN, failure=False)
        return series, failed
    try:
        series["current"], sources["current"] = forecast.read_current(
            read_range, lat, lon, start, end
        )
    except OceanDataError as exc:
        miss("current", dataset, exc.reason)
    except Exception as exc:  # noqa: BLE001 - an injected reader's own error; never secrets
        app.logger.warning("outlook current failed: %s", type(exc).__name__)
        miss("current", dataset, f"the data service failed ({type(exc).__name__})")
    return series, failed


def build(app: Flask, conn: sqlite3.Connection, site: sqlite3.Row, owner: int) -> tuple[dict, bool]:
    """The ``Outlook`` (docs/api.md) for ``owner`` (the yardstick is theirs), and whether a
    source failed (so it is kept briefly)."""
    now = utc_now()
    lat, lon = site["lat"], site["lon"]
    sources: dict = {}
    missing: list[str] = []
    failed = False

    exp, reason = site_exposure(app, conn, site)
    if exp is None:
        missing.append("exposure")
        sources["exposure"] = {"dataset": exposure.TILEJSON_URL, "reason": reason}
        failed = True
    else:
        sources["exposure"] = {"source": exp["source"], "computed_at": exp["computed_at"]}
    payload = {
        "site_id": site["id"],
        "generated_at": forecast.iso(now),
        "exposure": exp,
        "days": [],
        "sources": sources,
        "missing": missing,
        "yardstick": yardstick(conn, owner),
    }
    if exp is not None and exp["inland"]:
        return payload, False

    windows = forecast.day_windows(now, lon)
    series, failed_series = _forecast_series(app, lat, lon, windows, sources, missing)
    failed = failed or failed_series
    payload["days"] = forecast.daily(
        windows, series, exp["fetch_m"] if exp else None, payload["yardstick"]
    )
    return payload, failed


def outlook(app: Flask, conn: sqlite3.Connection, site: sqlite3.Row, owner: int) -> dict:
    """The site's outlook for ``owner``, from the cache while fresh (kept per owner: the
    yardstick in it is personal)."""
    keep = float(app.config.get("OUTLOOK_CACHE_S", CACHE_S))
    retry = float(app.config.get("OUTLOOK_RETRY_S", RETRY_S))

    def compute():
        payload, failed = build(app, conn, site, owner)
        return payload, retry if failed else keep

    key = (owner, site["id"], site["lat"], site["lon"], site["kind"])
    return app.extensions["outlook_cache"].get(key, compute)
