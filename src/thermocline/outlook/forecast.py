"""Forecast series for a site and the daily calls built from them (ADR 0050).

Each source answers a whole time range in one request: WaveWatch III waves and GFS wind from
ERDDAP (the datasets the ocean package already reads: ``conditions.WAVES``, ``particles.WIND``)
and the Copernicus hourly currents (``particles.CURRENTS``) through the toolbox. A day is the
site's daytime window in nautical time; each factor's value for the day is its worst hour.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import requests

from ..ocean import conditions, particles
from ..ocean.erddap import FetchError, GridSource, NoData, OceanDataError, build_url
from . import exposure, levels

DAY_START_H, DAY_END_H = 8, 17  # the day window at the site, both ends included
HORIZON_DAYS = 3  # Frank, 2026-12-02: "keep the outlook limited to 3 days" (ADR 0050)
CONFIDENT_DAYS = 3  # days 1-3 "confident", any later day "less certain"
TIMEOUT_S = 60

EXPOSURE_NOTES = {
    "wind": {
        "onshore": "onshore here",
        "partial": "partly sheltered here",
        "offshore": "offshore here",
    },
    "waves": {
        "onshore": "rolling in here",
        "partial": "partly sheltered here",
        "offshore": "blocked by land here",
    },
}
UNKNOWN_NOTE = "exposure unknown, counted as onshore"
LONG_PERIOD_NOTE = "long-period swell"
YARDSTICK_NOTES = {
    "waves": "rougher than any dive you've logged",
    "current": "stronger than any dive you've logged",
}
FACTORS = ("wind", "waves", "current")

__all__ = [
    "WAVES",
    "WIND",
    "GridSeries",
    "OceanDataError",
    "Series",
    "Window",
    "current_series",
    "daily",
    "day_windows",
    "open_cmems_range",
    "read_current",
    "read_series",
]


@dataclass(frozen=True)
class SeriesSource:
    """An ERDDAP dataset read as a time series at one grid cell."""

    key: str
    grid: GridSource  # dataset, server, variables, resolution, extra dims, 0..360 longitudes
    step_hours: int


_WAVES = conditions.WAVES[0]
WAVES = SeriesSource(
    "waves",
    GridSource(
        _WAVES.dataset, ("Thgt", "Tper", "Tdir"), _WAVES.server, _WAVES.resolution, _WAVES.start,
        cells=1, days=0, extra_dims=_WAVES.extra_dims, lon360=_WAVES.lon360,
    ),
    step_hours=1,
)  # fmt: skip
WIND = SeriesSource(
    "wind",
    GridSource(
        particles.WIND.dataset, (particles.WIND.u, particles.WIND.v), particles.WIND.server,
        particles.WIND.resolution, particles.WIND.start, cells=1, days=0, lon360=True,
    ),
    step_hours=particles.WIND.step_hours,
)  # fmt: skip


@dataclass
class Series:
    times: list[datetime]  # UTC, ascending
    values: dict[str, list[float]]
    lat: float  # the grid cell that answered
    lon: float
    step_hours: int


@dataclass
class GridSeries:
    """Copernicus surface currents over an area and time range."""

    times: list[str]  # ISO UTC
    lats: list[float]  # ascending
    lons: list[float]  # ascending
    u: list[list[float]]  # per time, row-major, south row first
    v: list[list[float]]


@dataclass(frozen=True)
class Window:
    date: date
    start: datetime
    end: datetime


def iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def nautical_offset(lon: float) -> int:
    """Hours from UTC in nautical time, as for the dive sheet's current (ADR 0048)."""
    return round(lon / 15)


def day_windows(now: datetime, lon: float, days: int = HORIZON_DAYS) -> list[Window]:
    """The day windows from the site's today, in UTC."""
    offset = timedelta(hours=nautical_offset(lon))
    today = (now.astimezone(UTC) + offset).date()
    out = []
    for i in range(days):
        d = today + timedelta(days=i)
        start = datetime(d.year, d.month, d.day, DAY_START_H, tzinfo=UTC) - offset
        end = datetime(d.year, d.month, d.day, DAY_END_H, tzinfo=UTC) - offset
        out.append(Window(d, start, end))
    return out


# --- ERDDAP series -----------------------------------------------------------------------------

_MESSAGE = re.compile(r'message="(.*)";', re.DOTALL)


def series_url(src: SeriesSource, lat: float, lon: float, start: datetime) -> str:
    """One cell either side of the site, from ``start`` to the dataset's newest step."""
    return build_url(src.grid, lat, lon, start.date(), start=f"({iso(start)})", stop="last")


def _valid(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def parse_series(payload: dict, src: SeriesSource, lat: float, lon: float) -> Series:
    """The series at the nearest grid cell with values (cells over land have none)."""
    table = payload["table"]
    names = table["columnNames"]
    i_time, i_lat, i_lon = names.index("time"), names.index("latitude"), names.index("longitude")
    i_vars = [names.index(v) for v in src.grid.variables]
    cells: dict[tuple[float, float], list] = {}
    for row in table["rows"]:
        if all(_valid(row[i]) for i in i_vars):
            cells.setdefault((row[i_lat], row[i_lon]), []).append(row)
    if not cells:
        raise NoData(f"{src.grid.dataset}: no values near the site (land)")
    want = lon % 360.0 if src.grid.lon360 else lon
    coslat = math.cos(math.radians(lat))

    def distance(cell):
        dlon = abs(cell[1] - want)
        return (cell[0] - lat) ** 2 + (min(dlon, 360 - dlon) * coslat) ** 2

    cell = min(cells, key=distance)
    rows = sorted(cells[cell], key=lambda r: r[i_time])
    cell_lon = cell[1] - 360.0 if src.grid.lon360 and cell[1] > 180.0 else cell[1]
    return Series(
        times=[datetime.fromisoformat(r[i_time]) for r in rows],
        values={
            v: [float(r[i]) for r in rows] for v, i in zip(src.grid.variables, i_vars, strict=True)
        },
        lat=float(cell[0]),
        lon=float(cell_lon),
        step_hours=src.step_hours,
    )


def read_series(session, src: SeriesSource, lat: float, lon: float, start: datetime):
    """``(Series, source)`` for the site from ``start``; raises ``OceanDataError``."""
    url = series_url(src, lat, lon, start)
    try:
        resp = session.get(url, timeout=TIMEOUT_S)
    except requests.RequestException as exc:
        raise FetchError(f"{src.grid.dataset}: {type(exc).__name__}", url) from exc
    if resp.status_code != 200:
        match = _MESSAGE.search(resp.text or "")
        message = " ".join((match.group(1) if match else resp.text or "").split())[:200]
        raise FetchError(
            f"{src.grid.dataset}: HTTP {resp.status_code}: {message}".rstrip(": "), url
        )
    try:
        series = parse_series(resp.json(), src, lat, lon)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise FetchError(f"{src.grid.dataset}: unreadable response ({exc})", url) from exc
    return series, {
        "dataset": src.grid.dataset,
        "url": url,
        "lat": series.lat,
        "lon": series.lon,
        "first": iso(series.times[0]),
        "last": iso(series.times[-1]),
    }


# --- Copernicus currents -----------------------------------------------------------------------

CURRENT_NOTE = (
    "modelled surface current (Copernicus Marine global analysis and forecast, 1/12 degree, "
    "hourly) at the nearest model water cell"
)


def open_cmems_range(
    src, bbox, start: datetime, end: datetime, *, username, password
) -> GridSeries:
    """Surface u/v from Copernicus Marine for an area over a time range (needs the network)."""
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
            minimum_depth=0,
            maximum_depth=1,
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


def current_series(grid: GridSeries, lat: float, lon: float) -> Series | None:
    """The series at the nearest cell that is water (has values); None if all are land."""
    width = len(grid.lons)
    coslat = math.cos(math.radians(lat))
    best = None
    for r, cell_lat in enumerate(grid.lats):
        for c, cell_lon in enumerate(grid.lons):
            k = r * width + c
            if not any(_valid(step[k]) for step in grid.u):
                continue
            d = (cell_lat - lat) ** 2 + ((cell_lon - lon) * coslat) ** 2
            if best is None or d < best[0]:
                best = (d, k, cell_lat, cell_lon)
    if best is None:
        return None
    _d, k, cell_lat, cell_lon = best
    keep = [i for i, step in enumerate(grid.u) if _valid(step[k]) and _valid(grid.v[i][k])]
    return Series(
        times=[datetime.fromisoformat(grid.times[i]) for i in keep],
        values={"u": [grid.u[i][k] for i in keep], "v": [grid.v[i][k] for i in keep]},
        lat=round(cell_lat, 4),
        lon=round(cell_lon, 4),
        step_hours=particles.CURRENTS.step_hours,
    )


def read_current(read_range, lat: float, lon: float, start: datetime, end: datetime):
    """``(Series, source)`` from Copernicus round the site; raises ``OceanDataError``."""
    near = conditions.COPERNICUS_NEAR_DEG
    grid = read_range(
        particles.CURRENTS, (lon - near, lat - near, lon + near, lat + near), start, end
    )
    series = current_series(grid, lat, lon)
    if series is None or not series.times:
        raise NoData(f"no model water within {near} degrees of the site")
    return series, {
        "dataset": particles.CURRENTS.dataset,
        "url": None,
        "lat": series.lat,
        "lon": series.lon,
        "first": iso(series.times[0]),
        "last": iso(series.times[-1]),
        "note": CURRENT_NOTE,
    }


# --- daily calls -------------------------------------------------------------------------------


def _covers(series: Series, w: Window) -> bool:
    slack = timedelta(hours=series.step_hours - 1)
    return (
        series.times[0] <= w.start + slack
        and series.times[-1] >= w.end - slack
        and any(w.start <= t <= w.end for t in series.times)
    )


def _wind_hour(series: Series, i: int, fetch):
    u, v = series.values[particles.WIND.u][i], series.values[particles.WIND.v][i]
    speed, frm = math.hypot(u, v), math.degrees(math.atan2(-u, -v)) % 360.0
    rel = exposure.relation(fetch, frm)
    level = levels.wind_level(speed, None if rel == "unknown" else rel)
    return (
        level,
        speed,
        {
            "speed_ms": round(speed, 2),
            "from_deg": round(frm) % 360,
            "from_compass": exposure.compass16(frm),
            "exposure": rel,
        },
    )


def _wave_hour(series: Series, i: int, fetch):
    height, period, frm = (series.values[k][i] for k in WAVES.grid.variables)
    rel = exposure.relation(fetch, frm)
    level = levels.wave_level(height, period, None if rel == "unknown" else rel)
    return (
        level,
        height,
        {
            "height_m": round(height, 2),
            "period_s": round(period, 1),
            "from_deg": round(frm) % 360,
            "from_compass": exposure.compass16(frm),
            "exposure": rel,
        },
    )


def _current_hour(series: Series, i: int, fetch):
    speed, toward = conditions.current_from_uv(series.values["u"][i], series.values["v"][i])
    return (
        levels.current_level(speed),
        speed,
        {
            "speed_ms": round(speed, 2),
            "toward_deg": round(toward) % 360,
        },
    )


HOURS = {"wind": _wind_hour, "waves": _wave_hour, "current": _current_hour}


def _factor(key: str, series: Series, w: Window, fetch) -> dict | None:
    """The factor's worst hour in the window: highest level, then highest value."""
    best = None
    for i, t in enumerate(series.times):
        if not w.start <= t <= w.end:
            continue
        level, value, fields = HOURS[key](series, i, fetch)
        if best is None or (level, value) > (best[0], best[1]):
            best = (level, value, {"level": level, **fields, "time": iso(t)})
    return None if best is None else best[2]


def _notes(key: str, factor: dict, yardstick: dict) -> list[str]:
    notes = []
    rel = factor.get("exposure")
    if rel == "unknown":
        notes.append(UNKNOWN_NOTE)
    elif rel:
        notes.append(EXPOSURE_NOTES[key][rel])
    if key == "waves":
        if levels.is_long_period(
            factor["height_m"], factor["period_s"], None if rel == "unknown" else rel
        ):
            notes.append(LONG_PERIOD_NOTE)
        logged = yardstick.get("wave_height_m")
        if logged is not None and rel != "offshore" and factor["height_m"] > logged:
            notes.append(YARDSTICK_NOTES["waves"])
    if key == "current":
        logged = yardstick.get("current_speed_ms")
        if logged is not None and factor["speed_ms"] > logged:
            notes.append(YARDSTICK_NOTES["current"])
    return notes


def daily(windows: list[Window], series: dict, fetch, yardstick: dict) -> list[dict]:
    """One call per window that every source that answered covers. ``series`` maps a factor
    to its ``Series`` or None (missing); ``fetch`` is the site's profile or None (unknown);
    ``yardstick`` holds the largest logged ``wave_height_m`` and ``current_speed_ms``."""
    used = {k: s for k, s in series.items() if s is not None and s.times}
    if not used:
        return []
    out = []
    for n, w in enumerate(windows):
        if not all(_covers(s, w) for s in used.values()):
            continue
        factors = {}
        for key in FACTORS:
            if key in used and (f := _factor(key, used[key], w, fetch)) is not None:
                factors[key] = f
        level = levels.day_level(f["level"] for f in factors.values())
        if level is None:
            continue
        order = sorted(factors, key=lambda k: (-factors[k]["level"], FACTORS.index(k)))
        out.append(
            {
                "date": w.date.isoformat(),
                "level": level,
                "label": levels.LEVELS[level],
                "confidence": "confident" if n < CONFIDENT_DAYS else "less certain",
                "window": {"start": iso(w.start), "end": iso(w.end)},
                "reasons": [
                    {
                        "factor": k,
                        "level": factors[k]["level"],
                        "notes": _notes(k, factors[k], yardstick),
                    }
                    for k in order
                ],
                "factors": factors,
            }
        )
    return out
