"""Ocean conditions at a point and date, from NOAA CoastWatch ERDDAP, Copernicus Marine
(currents, ADR 0048) and local astronomy.

Each value has an ordered list of datasets; the first that answers wins, so gap-filled
or long-running products come first and near-real-time or composite products fill in.
A value that cannot be had is ``None`` and ``sources[field]`` says why. Nothing here
raises for a missing value: partial results are normal.

Dataset ids, variables, grids and first dates were read from the live ERDDAP info pages
on 2026-11-30 (``<server>/erddap/info/<dataset>/index.csv``).
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from . import particles
from .bleaching import baa_to_alert
from .erddap import GridSource, NoValueNearby, OceanDataError, PointResult, point_value
from .moon import moon_phase

PFEG = "https://coastwatch.pfeg.noaa.gov/erddap"
CW = "https://coastwatch.noaa.gov/erddap"
SURFACE = "[(0.0)]"  # single altitude/depth level some datasets carry

SST = [
    # MUR L4 v4.1, 0.01 degree, gap-free (land masked), ~1 day behind.
    GridSource("jplMURSST41", ("analysed_sst",), PFEG, 0.01, date(2002, 6, 1), cells=3),
    # NOAA Coral Reef Watch CoralTemp, 5 km, back to 1985.
    GridSource("noaacrwsstDaily", ("analysed_sst",), CW, 0.05, date(1985, 1, 1)),
]
CHLOROPHYLL = [
    # DINEOF gap-filled (no cloud holes), 9 km, S-NPP + NOAA-20, science quality.
    GridSource(
        "nesdisVHNnoaaSNPPnoaa20chlaGapfilledDaily",
        ("chlor_a",),
        PFEG,
        0.0833333,
        date(2018, 5, 30),
        cells=1,
        days=2,
        extra_dims=SURFACE,
    ),
    # NOAA-20 VIIRS near real time, 4 km (S-NPP ended 2026-11-02).
    GridSource(
        "nesdisVHNnoaa20chlaDaily",
        ("chlor_a",),
        PFEG,
        0.0375,
        date(2021, 8, 26),
        days=2,
        extra_dims=SURFACE,
    ),
    GridSource(
        "erdMH1chla1day_R2022NRT", ("chlorophyll",), PFEG, 0.0416667, date(2022, 3, 1), days=2
    ),
    GridSource(
        "erdMH1chla1day",
        ("chlorophyll",),
        PFEG,
        0.0416667,
        date(2003, 1, 1),
        end=date(2022, 7, 24),
        days=2,
    ),
    GridSource(
        "erdMH1chla8day_R2022NRT",
        ("chlorophyll",),
        PFEG,
        0.0416667,
        date(2022, 3, 2),
        cells=1,
        days=8,
    ),
    GridSource(
        "erdMH1chla8day",
        ("chlorophyll",),
        PFEG,
        0.0416667,
        date(2003, 1, 5),
        end=date(2022, 5, 21),
        cells=1,
        days=8,
    ),
]
KD490 = [
    # DINEOF gap-filled Kd490, 9 km, VIIRS + Sentinel-3A OLCI.
    GridSource(
        "nesdisNPPN20S3AkdSCIDINEOFDaily",
        ("kd_490",),
        PFEG,
        0.0833333,
        date(2018, 2, 9),
        cells=1,
        days=2,
        extra_dims=SURFACE,
    ),
    GridSource("erdMH1kd4901day_R2022NRT", ("Kd_490",), PFEG, 0.0416667, date(2022, 3, 1), days=2),
    GridSource(
        "erdMH1kd4901day",
        ("k490",),
        PFEG,
        0.0416667,
        date(2003, 1, 1),
        end=date(2022, 7, 26),
        days=2,
    ),
    GridSource(
        "erdMH1kd4908day_R2022NRT",
        ("Kd_490",),
        PFEG,
        0.0416667,
        date(2022, 3, 2),
        cells=1,
        days=8,
    ),
    GridSource(
        "erdMH1kd4908day",
        ("k490",),
        PFEG,
        0.0416667,
        date(2003, 1, 5),
        end=date(2022, 5, 29),
        cells=1,
        days=8,
    ),
]
WAVES = [
    # WaveWatch III global, 0.5 degree, hourly; pfeg redirects to PacIOOS (ww3_global).
    GridSource(
        "NWW3_Global_Best",
        ("Thgt",),
        PFEG,
        0.5,
        date(2017, 1, 1),
        cells=1,
        days=0,
        extra_dims=SURFACE,
        lon360=True,
    ),
]
CURRENTS = [
    # Absolute geostrophic velocity from altimetry, 0.25 degree, daily. Used for dives before
    # the Copernicus model (particles.CURRENTS.start), without a login, or when it fails.
    GridSource("nesdisSSH1day", ("ugos", "vgos"), PFEG, 0.25, date(2017, 2, 13), cells=1, days=3),
]
CRW_DHW = [GridSource("noaacrwdhwDaily", ("degree_heating_week",), CW, 0.05, date(1985, 3, 25))]
CRW_BAA = [GridSource("noaacrwbaa7dDaily", ("bleaching_alert_area",), CW, 0.05, date(1985, 3, 31))]
CRW_HOTSPOT = [GridSource("noaacrwhotspotDaily", ("hotspot",), CW, 0.05, date(1985, 1, 1))]

# Copernicus Marine's surface currents, the ones the map's particles use (ADR 0045, 0048).
COPERNICUS_NEAR_DEG = 0.2  # how far from the site to look for a model water cell
COPERNICUS_CURRENT_NOTE = (
    "modelled surface current (Copernicus Marine global analysis and forecast, 1/12 degree) "
    "at the nearest model water cell, at the model step nearest the dive's start; the "
    "start's wall-clock time has no zone and is taken as nautical time (UTC offset = "
    "longitude / 15, rounded)"
)
CURRENT_NOTE = (
    "absolute geostrophic velocity from satellite altimetry: no wind-driven or tidal "
    "part, 0.25 degree grid, unreliable within a few degrees of the equator"
)
INLAND_REASON = (
    "inland water: no sea-temperature product has sea within reach of the site, so the wave "
    "model's nearest sea cell does not describe it"
)
MOON_NOTE = (
    "computed locally (Meeus, Astronomical Algorithms); a dive's start_local carries no "
    "time zone and is treated as UTC (phase error under 0.02)"
)


class PoliteSession:
    """Wraps a requests-like session: requests go one at a time with a pause between."""

    def __init__(self, session, delay: float, sleep: Callable[[float], None]):
        self._session, self._delay, self._sleep = session, delay, sleep
        self._first = True

    def get(self, url, **kwargs):
        if not self._first and self._delay > 0:
            self._sleep(self._delay)
        self._first = False
        return self._session.get(url, **kwargs)


def _inland(sst, errors: list) -> bool:
    """No sea at the site: every gap-free sea-temperature product answered, with no value
    within reach (not an outage, and not a date the products don't cover yet)."""
    return sst is None and bool(errors) and all(isinstance(e, NoValueNearby) for e in errors)


def current_from_uv(u: float, v: float) -> tuple[float, float]:
    """Speed (m/s) and the direction the water flows TOWARD (degrees true)."""
    return math.hypot(u, v), math.degrees(math.atan2(u, v)) % 360.0


def dive_hour(when: datetime | None, day: date, lon: float, step_hours: int) -> datetime:
    """The model step nearest the dive's start, in UTC. A naive ``when`` is wall-clock time,
    taken as nautical time (UTC offset = longitude / 15, rounded); without one, noon UTC."""
    if when is None:
        utc = datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
    elif when.tzinfo is None:
        utc = when.replace(tzinfo=UTC) - timedelta(hours=round(lon / 15))
    else:
        utc = when.astimezone(UTC)
    step = step_hours * 3600
    return datetime.fromtimestamp(math.floor(utc.timestamp() / step + 0.5) * step, UTC)


def nearest_water(grid: particles.Grid, lat: float, lon: float):
    """``(lat, lon, u, v)`` of the grid's water cell nearest the point, or None (all land)."""
    scale = math.cos(math.radians(lat))
    best = None
    for r, cell_lat in enumerate(grid.lats):
        for c, cell_lon in enumerate(grid.lons):
            k = r * len(grid.lons) + c
            u, v = grid.u[k], grid.v[k]
            if math.isnan(u) or math.isnan(v):
                continue
            d = (cell_lat - lat) ** 2 + ((cell_lon - lon) * scale) ** 2
            if best is None or d < best[0]:
                best = (d, cell_lat, cell_lon, u, v)
    return None if best is None else best[1:]


def _copernicus_current(read, lat: float, lon: float, day: date, when: datetime | None):
    """``((u, v), source)`` from the Copernicus model, or ``(None, attempt)`` saying why not."""
    src = particles.CURRENTS
    hour = dive_hour(when, day, lon, src.step_hours)
    near = COPERNICUS_NEAR_DEG
    try:
        grid = read((lon - near, lat - near, lon + near, lat + near), hour)
    except OceanDataError as exc:
        return None, {"dataset": src.dataset, "reason": exc.reason, "url": None}
    cell = nearest_water(grid, lat, lon)
    if cell is None:
        reason = f"no model water within {near} degrees of the site"
        return None, {"dataset": src.dataset, "reason": reason, "url": None}
    cell_lat, cell_lon, u, v = cell
    return (u, v), {
        "dataset": src.dataset,
        "date_used": hour.date().isoformat(),
        "time_used": grid.time,
        "url": None,
        "lat": round(cell_lat, 4),
        "lon": round(cell_lon, 4),
        "note": COPERNICUS_CURRENT_NOTE,
    }


def _first_answer(
    session,
    candidates: list[GridSource],
    lat: float,
    lon: float,
    day: date,
    today,
    errors: list | None = None,
) -> tuple[PointResult | None, GridSource | None, dict]:
    tried = []
    for src in candidates:
        try:
            result = point_value(session, src, lat, lon, day, today=today)
        except OceanDataError as exc:
            if errors is not None:
                errors.append(exc)
            tried.append({"dataset": src.dataset, "reason": exc.reason, "url": exc.url})
            continue
        source = {
            "dataset": src.dataset,
            "date_used": result.date_used,
            "url": result.url,
            "lat": result.lat,
            "lon": result.lon,
        }
        if tried:
            source["tried"] = tried
        return result, src, source
    return (
        None,
        None,
        {
            "dataset": None,
            "date_used": None,
            "url": tried[-1]["url"] if tried else None,
            "reason": " | ".join(t["reason"] for t in tried) or "no dataset configured",
            "tried": tried,
        },
    )


# Decimal places kept per value: finer than any of these products resolve.
PRECISION = {
    "sst_c": 3,
    "chlorophyll_mg_m3": 4,
    "kd490_per_m": 4,
    "wave_height_m": 2,
    "dhw_c_weeks": 2,
}


def _single(
    result: PointResult | None, src: GridSource | None, field: str | None = None
) -> float | None:
    if result is None:
        return None
    value = result.values[src.variables[0]]
    return round(value, PRECISION[field]) if field in PRECISION else value


def compute_conditions(
    lat: float,
    lon: float,
    day: date,
    *,
    session,
    when: datetime | None = None,
    sleep: Callable[[float], None] | None = None,
    delay: float = 0.0,
    today: date | None = None,
    copernicus_currents: Callable[[tuple, datetime], particles.Grid] | None = None,
) -> dict:
    """The ``conditions_snapshot`` measurements for (lat, lon) on ``day`` plus ``sources``.

    ``when`` (naive = UTC) sets the instant for the moon; default noon UTC on ``day``.
    Requests are sequential with ``delay`` seconds between them. ``copernicus_currents``
    reads the Copernicus surface currents for an area ``(w, s, e, n)`` and hour; with it,
    currents come from the model from ``particles.CURRENTS.start``, else from NOAA.
    """
    polite = PoliteSession(session, delay, sleep or time.sleep)
    out: dict = {}
    sources: dict = {}

    def fetch(candidates, errors=None):
        return _first_answer(polite, candidates, lat, lon, day, today, errors)

    sst_errors: list = []
    for field, candidates in (
        ("sst_c", SST),
        ("chlorophyll_mg_m3", CHLOROPHYLL),
        ("kd490_per_m", KD490),
        ("wave_height_m", WAVES),
    ):
        if field == "wave_height_m" and _inland(out["sst_c"], sst_errors):
            out[field] = None
            sources[field] = {
                "dataset": None,
                "date_used": None,
                "url": None,
                "reason": INLAND_REASON,
                "tried": [],
            }
            continue
        result, src, source = fetch(candidates, sst_errors if field == "sst_c" else None)
        out[field] = _single(result, src, field)
        sources[field] = source

    model, attempt = None, None
    if copernicus_currents is not None and day >= particles.CURRENTS.start:
        model, attempt = _copernicus_current(copernicus_currents, lat, lon, day, when)
    if model is not None:
        speed, toward = current_from_uv(*model)
        out["current_speed_ms"] = round(speed, 3)
        out["current_dir_deg"] = round(toward, 1)
        source = attempt
    else:
        result, _src, source = fetch(CURRENTS)
        if result is None:
            out["current_speed_ms"] = out["current_dir_deg"] = None
        else:
            speed, toward = current_from_uv(result.values["ugos"], result.values["vgos"])
            out["current_speed_ms"] = round(speed, 3)
            out["current_dir_deg"] = round(toward, 1)
            source["note"] = CURRENT_NOTE
        if attempt is not None:
            source["tried"] = [attempt, *source.get("tried", [])]
    sources["current_speed_ms"] = source
    sources["current_dir_deg"] = dict(source)

    dhw_result, dhw_src, dhw_source = fetch(CRW_DHW)
    out["dhw_c_weeks"] = _single(dhw_result, dhw_src, "dhw_c_weeks")
    sources["dhw_c_weeks"] = dhw_source

    baa_result, baa_src, baa_source = fetch(CRW_BAA)
    hot_result, hot_src, hot_source = fetch(CRW_HOTSPOT)
    baa, hotspot = _single(baa_result, baa_src), _single(hot_result, hot_src)
    dhw = out["dhw_c_weeks"]
    inputs = {"baa": baa, "dhw": dhw, "hotspot": hotspot}
    input_sources = {"baa": baa_source, "hotspot": hot_source}
    if baa is None and dhw is None:
        out["bleaching_alert"] = None
        sources["bleaching_alert"] = {
            "dataset": None,
            "date_used": None,
            "url": baa_source.get("url"),
            "reason": "neither a Bleaching Alert Area code nor DHW was available",
            "inputs": inputs,
            "input_sources": input_sources,
        }
    else:
        out["bleaching_alert"] = baa_to_alert(baa, dhw, hotspot)
        base = baa_source if baa is not None else dhw_source
        sources["bleaching_alert"] = {
            "dataset": base["dataset"],
            "date_used": base["date_used"],
            "url": base["url"],
            "method": "baa_to_alert (CRW 5-level; capped BAA extended from DHW)",
            "inputs": inputs,
            "input_sources": input_sources,
        }

    instant = when or datetime(day.year, day.month, day.day, 12)
    phase, illumination = moon_phase(instant)
    out["moon_phase"] = round(phase, 4)
    out["moon_illumination"] = round(illumination, 4)
    moon_source = {
        "dataset": "local astronomy",
        "date_used": instant.date().isoformat(),
        "url": None,
        "time_used": instant.isoformat(),
        "note": MOON_NOTE,
    }
    sources["moon_phase"] = moon_source
    sources["moon_illumination"] = dict(moon_source)

    out["sources"] = sources
    return out
