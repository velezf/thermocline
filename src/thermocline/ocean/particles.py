"""Particle fields: gridded surface vectors for the map's animated particles (ADR 0044).

``wind``: NOAA GFS 10 m wind (``ugrd10m``, ``vgrd10m``) from PacIOOS's ERDDAP
(``ncep_global``; NOAA CoastWatch's ``NCEP_Global_Best`` redirects there). The model's grid is
0.5 degrees every 3 hours and runs a week ahead, so the 3-hour slot at or before now always
has a value: the latest run's forecast for now, as Windy shows. It is fetched at 1 degree
(stride 2), 360 x 181 cells in one CSV request (~3.5 MB, ~10 s), and kept for the slot.

A grid goes to the browser as JSON: its corner and spacing, the u and v ranges, and the
values quantised to one byte each (u, v interleaved, south row first, west to east), base64.
"""

from __future__ import annotations

import base64
import csv
import io
import math
import threading
import urllib.parse
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

import requests

from .erddap import FetchError, OceanDataError


@dataclass(frozen=True)
class FieldSource:
    id: str
    server: str  # ERDDAP base URL, ending in /erddap
    dataset: str
    u: str
    v: str
    step_hours: int  # the model's time step
    stride: int  # grid cells to skip (2 on a 0.5 degree grid = 1 degree)
    resolution: float  # the dataset's grid spacing, degrees
    start: date  # first day with data
    units: str
    source: str  # shown to the person


WIND = FieldSource(
    id="wind",
    server="https://pae-paha.pacioos.hawaii.edu/erddap",
    dataset="ncep_global",
    u="ugrd10m",
    v="vgrd10m",
    step_hours=3,
    stride=2,
    resolution=0.5,
    start=date(2022, 12, 1),
    units="m/s",
    source="NOAA GFS 10 m wind (PacIOOS ERDDAP, ncep_global)",
)
FIELDS = {WIND.id: WIND}
TIMEOUT_S = 90


@dataclass
class Grid:
    time: str
    lats: list[float]  # ascending (south first)
    lons: list[float]  # ascending (west first)
    u: list[float]  # row-major, south row first
    v: list[float]


def slot(src: FieldSource, now: datetime) -> datetime:
    """The model step at or before ``now`` (UTC)."""
    now = now.astimezone(UTC)
    hour = now.hour - now.hour % src.step_hours
    return now.replace(hour=hour, minute=0, second=0, microsecond=0)


def when_for(src: FieldSource, day: date | None, now: datetime) -> datetime:
    """The time to show: the current slot, or noon UTC on a past day."""
    if day is None or day >= now.astimezone(UTC).date():
        return slot(src, now)
    return datetime.combine(day, time(12), tzinfo=UTC)


def grid_url(src: FieldSource, when: datetime) -> str:
    t = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    top = 360.0 - src.resolution
    dims = f"[({t})][(-90.0):{src.stride}:(90.0)][(0.0):{src.stride}:({top})]"
    query = ",".join(f"{var}{dims}" for var in (src.u, src.v))
    return f"{src.server}/griddap/{src.dataset}.csv?{urllib.parse.quote(query, safe='(),:')}"


def _num(text: str) -> float:
    value = float(text)
    return 0.0 if math.isnan(value) else value


def parse_csv(text: str) -> Grid:
    """ERDDAP's griddap CSV (a header row, a units row, then time, lat, lon, u, v)."""
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 3 or rows[0][:3] != ["time", "latitude", "longitude"] or len(rows[0]) < 5:
        raise OceanDataError("the grid service did not answer with a grid")
    cells: dict[tuple[float, float], tuple[float, float]] = {}
    when = rows[2][0]
    for row in rows[2:]:
        if len(row) < 5:
            continue
        cells[(float(row[1]), float(row[2]))] = (_num(row[3]), _num(row[4]))
    lats = sorted({lat for lat, _ in cells})
    lons = sorted({lon for _, lon in cells})
    u, v = [], []
    for lat in lats:
        for lon in lons:
            cu, cv = cells.get((lat, lon), (0.0, 0.0))
            u.append(cu)
            v.append(cv)
    return Grid(time=when, lats=lats, lons=lons, u=u, v=v)


def _quantise(values: list[float]) -> tuple[float, float, list[int]]:
    low, high = min(values), max(values)
    span = (high - low) or 1.0
    return low, high, [round((x - low) / span * 255) for x in values]


def _spacing(xs: list[float]) -> float:
    return round(xs[1] - xs[0], 6) if len(xs) > 1 else 1.0


def encode(grid: Grid) -> dict:
    u_min, u_max, qu = _quantise(grid.u)
    v_min, v_max, qv = _quantise(grid.v)
    data = bytes(b for pair in zip(qu, qv, strict=True) for b in pair)
    return {
        "width": len(grid.lons),
        "height": len(grid.lats),
        "lon0": grid.lons[0],
        "lat0": grid.lats[0],
        "dlon": _spacing(grid.lons),
        "dlat": _spacing(grid.lats),
        "uMin": round(u_min, 4),
        "uMax": round(u_max, 4),
        "vMin": round(v_min, 4),
        "vMax": round(v_max, 4),
        "data": base64.b64encode(data).decode("ascii"),
    }


def fetch_field(src: FieldSource, when: datetime, session) -> dict:
    url = grid_url(src, when)
    try:
        resp = session.get(url, timeout=TIMEOUT_S)
    except requests.RequestException as exc:
        raise FetchError(f"{src.dataset}: {type(exc).__name__}", url) from exc
    if resp.status_code >= 400:
        raise FetchError(f"{src.dataset}: HTTP {resp.status_code}", url)
    grid = parse_csv(resp.text)
    return {
        "field": src.id,
        "time": grid.time,
        "source": src.source,
        "units": src.units,
        **encode(grid),
    }


class FieldCache:
    """The latest fields, one per (field, time); a lock keeps two browsers from fetching twice."""

    def __init__(self, keep: int = 8):
        self.keep = keep
        self._items: dict[tuple[str, str], dict] = {}
        self._lock = threading.Lock()

    def get(self, src: FieldSource, when: datetime, session) -> dict:
        key = (src.id, when.isoformat())
        with self._lock:
            if key in self._items:
                return self._items[key]
            payload = fetch_field(src, when, session)
            self._items[key] = payload
            while len(self._items) > self.keep:
                self._items.pop(next(iter(self._items)))
            return payload


def particle_layers(requested: date | None, *, today: date) -> list[dict]:
    """The particle entries of ``GET /api/layers`` (docs/api.md) for a date."""
    day = requested if requested is not None and requested < today else today
    if day < WIND.start:
        return []
    url = "/api/particles/wind" + ("" if day == today else f"?date={day.isoformat()}")
    return [
        {
            "id": "wind_particles",
            "name": "Wind (GFS, 10 m)",
            "group": "Wind",
            "type": "particles",
            "field": "wind",
            "url": url,
            "speed": 0.35,  # pixels per animation frame per m/s
            "attribution": "NOAA GFS via PacIOOS",
            "opacity": 0.85,
            "time": "3-hourly",
            "date": day.isoformat(),
            "legend": {
                "unit": "m/s",
                "min": 0,
                "max": 20,
                "colors": ["#e6f1fa", "#7fd4e8", "#3fd0c9", "#f6b94a", "#ff6b6b"],
            },
            "default_on": False,
        }
    ]


def utc_now() -> datetime:
    return datetime.now(UTC)
