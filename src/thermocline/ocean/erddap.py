"""ERDDAP griddap point queries.

One request per dataset asks for a small box of grid cells around the point over a few
days (``.json`` table output, documented at
https://coastwatch.pfeg.noaa.gov/erddap/griddap/documentation.html). The nearest day
with a valid value wins, then the nearest cell, so cloud gaps, land-masked coastal
pixels and a day or two of publication lag are handled without extra requests.

When the time window runs past either end of a dataset, ERDDAP answers 404 naming the
axis limit; the query is retried once with ``last`` (newest step) or index ``0`` (oldest
step) as that end, which ERDDAP accepts in place of a value.
"""

from __future__ import annotations

import math
import re
import urllib.parse
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import requests


class OceanDataError(Exception):
    """A value could not be had; ``reason`` is human-readable, ``url`` the last query."""

    def __init__(self, reason: str, url: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.url = url


class NoData(OceanDataError):
    """The service answered, but there is no value for this place and date."""


class NoValueNearby(NoData):
    """The dataset answered for this date, but no cell within reach has a value (for a gap-free
    sea-temperature product: no sea there)."""


class FetchError(OceanDataError):
    """The service could not be reached or failed (worth trying again later)."""


@dataclass(frozen=True)
class GridSource:
    """One ERDDAP griddap dataset and how to ask it about a point."""

    dataset: str
    variables: tuple[str, ...]
    server: str  # ERDDAP base URL, ending in /erddap
    resolution: float  # grid spacing, degrees
    start: date  # first day with data
    end: date | None = None  # last day, for datasets that have stopped; None = ongoing
    cells: int = 2  # search radius in grid cells
    days: int = 1  # search window in days either side
    extra_dims: str = ""  # constraints between time and latitude, e.g. "[(0.0)]"
    lon360: bool = False  # longitude axis runs 0..360


@dataclass(frozen=True)
class PointResult:
    values: dict[str, float]
    date_used: str  # YYYY-MM-DD of the grid time that answered
    time_used: str  # ISO time as ERDDAP reported it
    lat: float  # grid cell centre that answered
    lon: float
    url: str


def _num(x: float) -> str:
    return repr(round(x, 4))


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def build_url(
    src: GridSource,
    lat: float,
    lon: float,
    day: date,
    *,
    start: str | None = None,
    stop: str | None = None,
) -> str:
    """The griddap ``.json`` query for a box around (lat, lon) over day +/- src.days.

    ``start``/``stop`` replace the time window ends (e.g. ``"0"`` or ``"last"``).
    """
    t0 = start or f"({(day - timedelta(days=src.days)).isoformat()}T00:00:00Z)"
    t1 = stop or f"({(day + timedelta(days=src.days)).isoformat()}T23:59:59Z)"
    span = src.cells * src.resolution
    lat_lim = 90.0 - src.resolution
    lat0 = _clamp(lat - span, -lat_lim, lat_lim)
    lat1 = _clamp(lat + span, -lat_lim, lat_lim)
    if src.lon360:
        lon = lon % 360.0
        lon0 = _clamp(lon - span, 0.0, 360.0 - src.resolution)
        lon1 = _clamp(lon + span, 0.0, 360.0 - src.resolution)
    else:
        lon_lim = 180.0 - src.resolution
        lon0 = _clamp(lon - span, -lon_lim, lon_lim)
        lon1 = _clamp(lon + span, -lon_lim, lon_lim)
    constraint = (
        f"[{t0}:1:{t1}]{src.extra_dims}"
        f"[({_num(lat0)}):1:({_num(lat1)})][({_num(lon0)}):1:({_num(lon1)})]"
    )
    query = ",".join(var + constraint for var in src.variables)
    return (
        f"{src.server}/griddap/{src.dataset}.json?"
        + urllib.parse.quote(query, safe="(),:")
    )


_MESSAGE = re.compile(r'message="(.*)";', re.DOTALL)


def _erddap_message(text: str) -> str:
    if (text or "").lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        return "HTML error page (no ERDDAP message)"
    match = _MESSAGE.search(text or "")
    message = match.group(1) if match else (text or "").strip()
    return " ".join(message.split())[:400]


def _get(session, url: str, timeout: float):
    try:
        response = session.get(url, timeout=timeout)
    except requests.RequestException as exc:
        raise FetchError(f"request failed: {exc}", url) from exc
    return response


def _valid(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text)  # Python 3.11+ reads the Z suffix


def select_nearest(
    payload: dict, src: GridSource, lat: float, lon: float, day: date
) -> tuple[dict[str, float], str, float, float] | None:
    """Pick the row nearest in day, then distance, then time of day (target 12:00 UTC).
    Returns (values, time, lat, lon) or None when no row has every variable valid."""
    table = payload["table"]
    names = table["columnNames"]
    i_time, i_lat, i_lon = names.index("time"), names.index("latitude"), names.index("longitude")
    i_vars = [names.index(v) for v in src.variables]
    target = datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
    want_lon = lon % 360.0 if src.lon360 else lon
    coslat = math.cos(math.radians(lat))
    best_key, best = None, None
    for row in table["rows"]:
        if not all(_valid(row[i]) for i in i_vars):
            continue
        when = _parse_time(row[i_time])
        dlon = abs(row[i_lon] - want_lon)
        dlon = min(dlon, 360.0 - dlon)
        key = (
            abs((when.date() - day).days),
            (row[i_lat] - lat) ** 2 + (dlon * coslat) ** 2,
            abs((when - target).total_seconds()),
        )
        if best_key is None or key < best_key:
            best_key, best = key, row
    if best is None:
        return None
    cell_lon = best[i_lon] - 360.0 if src.lon360 and best[i_lon] > 180.0 else best[i_lon]
    values = {v: float(best[i]) for v, i in zip(src.variables, i_vars, strict=True)}
    return values, best[i_time], float(best[i_lat]), float(cell_lon)


# A server that hides ERDDAP's error text (coastwatch.noaa.gov serves an HTML 404 page)
# gets one blind retry ending at ``last``, but only for recent dates, where publication
# lag is the likely cause; for older dates that retry could pull years of data.
BLIND_RETRY_DAYS = 60


def point_value(
    session,
    src: GridSource,
    lat: float,
    lon: float,
    day: date,
    *,
    timeout: float = 30,
    today: date | None = None,
) -> PointResult:
    """The value(s) of ``src.variables`` nearest to (lat, lon) on ``day``.

    Raises ``NoData`` when the dataset has nothing usable for this place and date, and
    ``FetchError`` when the service cannot be reached or fails.
    """
    window = timedelta(days=src.days)
    if day + window < src.start:
        raise NoData(f"{day} is before {src.dataset} starts ({src.start})")
    if src.end is not None and day - window > src.end:
        raise NoData(f"{day} is after {src.dataset} ends ({src.end})")

    start = stop = None
    url = build_url(src, lat, lon, day)
    while True:
        response = _get(session, url, timeout)
        if response.status_code == 200:
            break
        message = _erddap_message(response.text)
        if response.status_code == 404 and "axis#0=time" in message:
            if "greater than the axis maximum" in message and stop is None:
                stop = "last"
                url = build_url(src, lat, lon, day, start=start, stop=stop)
                continue
            if "less than the axis minimum" in message and start is None:
                start = "0"
                url = build_url(src, lat, lon, day, start=start, stop=stop)
                continue
        elif response.status_code == 404 and message.startswith("HTML") and stop is None:
            today = today or datetime.now(UTC).date()
            if day + window >= today - timedelta(days=BLIND_RETRY_DAYS):
                stop = "last"
                url = build_url(src, lat, lon, day, start=start, stop=stop)
                continue
        if response.status_code in (400, 404):
            raise NoData(f"{src.dataset}: {message}", url)
        raise FetchError(f"{src.dataset}: HTTP {response.status_code}: {message}", url)

    try:
        payload = response.json()
        picked = select_nearest(payload, src, lat, lon, day)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise FetchError(f"{src.dataset}: unreadable response ({exc})", url) from exc
    if picked is None:
        raise NoValueNearby(
            f"{src.dataset}: no valid value within {src.cells} cells "
            f"and {src.days} days (land, cloud or ice)",
            url,
        )
    values, when, cell_lat, cell_lon = picked
    return PointResult(
        values=values,
        date_used=_parse_time(when).date().isoformat(),
        time_used=when,
        lat=cell_lat,
        lon=cell_lon,
        url=url,
    )
