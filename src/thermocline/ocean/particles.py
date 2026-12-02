"""Particle fields: gridded surface vectors for the map's animated particles (ADR 0044).

``wind``: NOAA GFS 10 m wind (``ugrd10m``, ``vgrd10m``) from PacIOOS's ERDDAP
(``ncep_global``; NOAA CoastWatch's ``NCEP_Global_Best`` redirects there). The model's grid is
0.5 degrees every 3 hours and runs a week ahead, so the 3-hour slot at or before now always
has a value: the latest run's forecast for now, as Windy shows. It is fetched at 1 degree
(stride 2), 360 x 181 cells in one CSV request (~3.5 MB, ~10 s), and kept for the slot.

``currents``: the E.U. Copernicus Marine Service's global ocean analysis and forecast
(``cmems_mod_glo_phy_anfc_0.083deg_PT1H-m``, surface ``uo``/``vo``), 1/12 degree, hourly
means stamped on the hour, 10 days ahead (ADR 0047), through the ``copernicusmarine`` toolbox with the account in ``.env``
(ADR 0045). Its grid is too fine for the whole globe, so it is asked for the area in view,
rounded out to whole degrees and at most ``MAX_SPAN_DEG`` across, thinned to ``MAX_CELLS``
a side, and kept per step and area.

A grid goes to the browser as JSON: its corner and spacing, the u and v ranges, and the
values quantised to one byte each (u, v interleaved, south row first, west to east), base64.
Byte 0 means no data (land under the currents); values use 1 to 255.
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
from .layers import CMEMS_SURFACE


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
    kind: str = "erddap"  # "erddap" (CSV over HTTP) or "cmems" (the copernicusmarine toolbox)
    regional: bool = False  # asked for the area in view rather than the whole globe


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
CURRENTS = FieldSource(
    id="currents",
    server="",
    dataset="cmems_mod_glo_phy_anfc_0.083deg_PT1H-m",
    u="uo",
    v="vo",
    step_hours=1,
    stride=1,
    resolution=1 / 12,
    start=date(2022, 6, 1),
    units="m/s",
    source="Copernicus Marine global ocean analysis and forecast, surface currents "
    "(cmems_mod_glo_phy_anfc_0.083deg_PT1H-m)",
    kind="cmems",
    regional=True,
)
FIELDS = {WIND.id: WIND, CURRENTS.id: CURRENTS}
TIMEOUT_S = 90
MAX_CELLS = 360  # grid cells a side sent to the browser
MAX_SPAN_DEG = 40  # the widest area a regional field is asked for


class RegionError(ValueError):
    """The ``bbox`` for a regional field is missing or unusable."""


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
    return float(text)  # "NaN" stays NaN: no data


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
            cu, cv = cells.get((lat, lon), (math.nan, math.nan))
            u.append(cu)
            v.append(cv)
    return Grid(time=when, lats=lats, lons=lons, u=u, v=v)


def _quantise(values: list[float]) -> tuple[float, float, list[int]]:
    """Values to bytes 1..255 between their min and max; no data (NaN) to 0."""
    valid = [x for x in values if not math.isnan(x)]
    if not valid:
        raise OceanDataError("no data in this area")
    low, high = min(valid), max(valid)
    span = (high - low) or 1.0
    return low, high, [0 if math.isnan(x) else 1 + round((x - low) / span * 254) for x in values]


def thin(grid: Grid, max_cells: int) -> Grid:
    """Every n-th row and column, so neither side is longer than ``max_cells``."""
    n = math.ceil(max(len(grid.lats), len(grid.lons)) / max_cells)
    if n <= 1:
        return grid
    rows = range(0, len(grid.lats), n)
    cols = range(0, len(grid.lons), n)
    width = len(grid.lons)
    pick = [r * width + c for r in rows for c in cols]
    return Grid(
        time=grid.time,
        lats=[grid.lats[r] for r in rows],
        lons=[grid.lons[c] for c in cols],
        u=[grid.u[i] for i in pick],
        v=[grid.v[i] for i in pick],
    )


def parse_region(raw: str | None) -> tuple[float, float, float, float]:
    """``w,s,e,n`` -> the area rounded out to whole degrees; ``RegionError`` if unusable."""
    try:
        w, s, e, n = (float(x) for x in (raw or "").split(","))
    except ValueError:
        raise RegionError("bbox must be w,s,e,n") from None
    if not all(map(math.isfinite, (w, s, e, n))) or not (
        -180 <= w < e <= 180 and -90 <= s < n <= 90
    ):
        raise RegionError("bbox must be w,s,e,n within -180..180 and -90..90")
    if e - w > MAX_SPAN_DEG or n - s > MAX_SPAN_DEG:
        raise RegionError(f"zoom in: the area can be at most {MAX_SPAN_DEG} degrees across")
    return float(math.floor(w)), float(math.floor(s)), float(math.ceil(e)), float(math.ceil(n))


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


@dataclass
class GridSeries:
    """Copernicus surface currents over an area and time range."""

    times: list[str]  # ISO UTC
    lats: list[float]  # ascending
    lons: list[float]  # ascending
    u: list[list[float]]  # per time, row-major, south row first
    v: list[list[float]]


# The product's one surface level (m below the surface): asking for exactly it, rather than a
# range around it, keeps the toolbox from warning on every request.
SURFACE_DEPTH_M = -float(CMEMS_SURFACE)


def open_cmems_range(
    src: FieldSource, bbox, start: datetime, end: datetime, *, username: str, password: str
) -> GridSeries:
    """Surface u/v from Copernicus Marine for an area over a time range (needs the network).
    The map's particles read one step (``open_cmems``); the dive outlook reads days."""
    import copernicusmarine
    import numpy as np

    w, s, e, n = bbox
    try:
        ds = copernicusmarine.open_dataset(
            dataset_id=src.dataset,
            variables=[src.u, src.v],
            minimum_longitude=w,
            maximum_longitude=e,
            minimum_latitude=s,
            maximum_latitude=n,
            minimum_depth=SURFACE_DEPTH_M,
            maximum_depth=SURFACE_DEPTH_M,
            start_datetime=start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"),
            end_datetime=end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"),
            username=username,
            password=password,
        )
        u = ds[src.u].isel(depth=0).values
        v = ds[src.v].isel(depth=0).values
        lats = [float(x) for x in ds["latitude"].values]
        lons = [float(x) for x in ds["longitude"].values]
        times = [str(t) + "Z" for t in np.datetime_as_string(ds["time"].values, unit="s")]
    except Exception as exc:  # the toolbox raises its own types; never echo the password
        message = str(exc).replace(password, "***") if password else str(exc)
        raise FetchError(f"Copernicus Marine: {type(exc).__name__}: {message[:200]}") from exc
    if lats and lats[0] > lats[-1]:  # south row first
        lats, u, v = lats[::-1], u[:, ::-1, :], v[:, ::-1, :]
    return GridSeries(
        times=times,
        lats=lats,
        lons=lons,
        u=[[float(x) for x in step.ravel()] for step in u],
        v=[[float(x) for x in step.ravel()] for step in v],
    )


def open_cmems(src: FieldSource, bbox, when: datetime, *, username: str, password: str) -> Grid:
    """The surface u/v grid from Copernicus Marine for an area and step (needs the network)."""
    series = open_cmems_range(src, bbox, when, when, username=username, password=password)
    if not series.times:
        raise FetchError(f"Copernicus Marine: no step at {when.astimezone(UTC):%Y-%m-%dT%H:%M}Z")
    return Grid(
        time=series.times[0], lats=series.lats, lons=series.lons, u=series.u[0], v=series.v[0]
    )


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


def fetch_regional(src: FieldSource, when: datetime, bbox, opener, *, username, password) -> dict:
    grid = thin(opener(src, bbox, when, username=username, password=password), MAX_CELLS)
    return {
        "field": src.id,
        "time": grid.time,
        "source": src.source,
        "units": src.units,
        **encode(grid),
    }


class FieldCache:
    """The latest fields, one per (field, time, area); a lock per key keeps two browsers from
    fetching the same field twice without making wind wait for currents."""

    def __init__(self, keep: int = 24):
        self.keep = keep
        self._items: dict[tuple, dict] = {}
        self._locks: dict[tuple, threading.Lock] = {}
        self._guard = threading.Lock()

    def get(self, key: tuple, compute) -> dict:
        with self._guard:
            if key in self._items:
                return self._items[key]
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            with self._guard:
                if key in self._items:
                    return self._items[key]
            payload = compute()
            with self._guard:
                self._items[key] = payload
                self._locks.pop(key, None)
                while len(self._items) > self.keep:
                    self._items.pop(next(iter(self._items)))
            return payload


def particle_layers(requested: date | None, *, today: date, currents: bool = False) -> list[dict]:
    """The particle entries of ``GET /api/layers`` (docs/api.md) for a date; ``currents`` when
    a Copernicus Marine login is set."""
    day = requested if requested is not None and requested < today else today
    when = "" if day == today else f"?date={day.isoformat()}"
    out = []
    if currents and day >= CURRENTS.start:
        out.append(
            {
                "id": "current_particles",
                "name": "Current particles (Copernicus)",
                "group": "Currents",
                "type": "particles",
                "field": "currents",
                "url": "/api/particles/currents" + when,
                "regional": True,
                "water_only": True,  # kept to OpenStreetMap's coastline in the page (ADR 0046)
                "speed": 6,  # pixels per animation frame per m/s
                "attribution": "E.U. Copernicus Marine Service",
                "opacity": 0.85,
                "time": "hourly",
                "date": day.isoformat(),
                "legend": {
                    "unit": "m/s",
                    "quantity": "current_speed",  # shown in knots, as on the dive sheet
                    "min": 0,
                    "max": 2,
                    "colors": ["#e6f1fa", "#7fd4e8", "#3fd0c9", "#f6b94a", "#ff6b6b"],
                },
                "default_on": False,
            }
        )
    if day < WIND.start:
        return out
    url = "/api/particles/wind" + when
    return out + [
        {
            "id": "wind_particles",
            "name": "Wind (GFS, 10 m)",
            "group": "Wind",
            "type": "particles",
            "field": "wind",
            "url": url,
            "regional": False,
            "water_only": False,
            "speed": 0.35,  # pixels per animation frame per m/s
            "attribution": "NOAA GFS via PacIOOS",
            "opacity": 0.85,
            "time": "3-hourly",
            "date": day.isoformat(),
            "legend": {
                "unit": "m/s",
                "quantity": "wind_speed",  # knots for imperial units
                "min": 0,
                "max": 20,
                "colors": ["#e6f1fa", "#7fd4e8", "#3fd0c9", "#f6b94a", "#ff6b6b"],
            },
            "default_on": False,
        }
    ]


def utc_now() -> datetime:
    return datetime.now(UTC)
