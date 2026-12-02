"""Forecast series and the daily calls of the dive outlook (ADR 0050), on recorded and
synthetic series (no network)."""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from thermocline.outlook import exposure as X
from thermocline.outlook import forecast as F

FIXTURES = Path(__file__).parent / "fixtures" / "outlook"
KN = 1 / 1.943844492
LEE = (12.22, -68.356)
WINDWARD = (12.22, -68.195)


class FakeResponse:
    def __init__(self, status_code: int, body: bytes | str):
        self.status_code = status_code
        self.content = body if isinstance(body, bytes) else body.encode()
        self.text = self.content.decode("utf-8", "replace")
        self.ok = 200 <= status_code < 400

    def json(self):
        return json.loads(self.text)


class OutlookSession:
    """Stands in for ``requests.Session``: ERDDAP answers by dataset id (a fixture name, a
    ``FakeResponse`` or an exception), OpenFreeMap from the recorded tiles."""

    def __init__(self, routes: dict | None = None):
        self.routes = dict(routes or {})
        self.calls: list[str] = []

    def get(self, url, timeout=None, **kwargs):
        self.calls.append(url)
        if url == X.TILEJSON_URL:
            return FakeResponse(200, (FIXTURES / "tilejson.json").read_bytes())
        tile = re.search(r"/(\d+)/(\d+)/(\d+)\.pbf$", url)
        if tile:
            path = FIXTURES / "tiles" / ("-".join(tile.groups()) + ".pbf")
            return FakeResponse(200, path.read_bytes()) if path.exists() else FakeResponse(404, "")
        dataset = re.search(r"/griddap/([^/.?]+)\.json", url).group(1)
        route = self.routes.get(dataset)
        if isinstance(route, Exception):
            raise route
        if isinstance(route, FakeResponse):
            return route
        if route is None:
            return FakeResponse(404, 'Error {\n    code=404;\n    message="Not Found";\n}\n')
        return FakeResponse(200, (FIXTURES / f"{route}.json").read_bytes())

    def tile_calls(self):
        return [u for u in self.calls if u.endswith(".pbf")]


RECORDED = {"NWW3_Global_Best": "ww3_bonaire", "ncep_global": "gfs_bonaire"}


# --- day windows in nautical time ----------------------------------------------------------


def test_nautical_offset_is_longitude_over_15_rounded():
    assert F.nautical_offset(-68.3) == -5
    assert F.nautical_offset(-80.4) == -5
    assert F.nautical_offset(0.0) == 0
    assert F.nautical_offset(120.1) == 8


def test_day_windows_run_8_to_17_at_the_site_for_three_days():
    # Frank, 2026-12-02: "maybe just keep the outlook limited to 3 days though".
    windows = F.day_windows(datetime(2026, 12, 2, 15, tzinfo=UTC), -68.3)
    assert len(windows) == 3
    assert windows[0].date == date(2026, 12, 2)
    assert windows[0].start == datetime(2026, 12, 2, 13, tzinfo=UTC)
    assert windows[0].end == datetime(2026, 12, 2, 22, tzinfo=UTC)
    assert windows[2].date == date(2026, 12, 4)


def test_the_sites_today_can_be_utc_yesterday():
    # 02:00 UTC on 3 Dec is 21:00 on 2 Dec at UTC-5.
    windows = F.day_windows(datetime(2026, 12, 3, 2, tzinfo=UTC), -68.3)
    assert windows[0].date == date(2026, 12, 2)


# --- series from ERDDAP and Copernicus ------------------------------------------------------


def test_reads_the_wave_series_at_the_nearest_grid_cell():
    session = OutlookSession(RECORDED)
    start = datetime(2026, 12, 2, tzinfo=UTC)
    series, source = F.read_series(session, F.WAVES, *LEE, start)
    assert (series.lat, series.lon) == (12.0, -68.5)
    assert series.times[0] == start
    assert series.times[-1] == datetime(2026, 12, 8, 18, tzinfo=UTC)
    assert set(series.values) == {"Thgt", "Tper", "Tdir"}
    assert len(series.values["Thgt"]) == len(series.times)
    assert series.step_hours == 1
    assert source["dataset"] == "NWW3_Global_Best"
    assert source["url"] == session.calls[0]
    assert source["last"] == "2026-12-08T18:00:00Z"
    assert "last" in session.calls[0]  # asks up to the dataset's newest step


def test_reads_the_wind_series_every_three_hours():
    session = OutlookSession(RECORDED)
    series, source = F.read_series(session, F.WIND, *WINDWARD, datetime(2026, 12, 2, tzinfo=UTC))
    assert series.step_hours == 3
    assert set(series.values) == {"ugrd10m", "vgrd10m"}
    assert source["dataset"] == "ncep_global"


def test_a_failing_series_service_is_an_error():
    session = OutlookSession({"NWW3_Global_Best": FakeResponse(503, "busy")})
    with pytest.raises(F.OceanDataError):
        F.read_series(session, F.WAVES, *LEE, datetime(2026, 12, 2, tzinfo=UTC))


def grid_series(cells: dict, hours: int = 48, t0=datetime(2026, 12, 2, tzinfo=UTC)):
    """A 2 x 2 Copernicus-like series; ``cells`` maps (row, col) to (u, v) or None (land)."""
    lats, lons = [12.0, 12.0833], [-68.4167, -68.3333]
    u, v = [], []
    for _ in range(hours):
        uu, vv = [], []
        for r in range(2):
            for c in range(2):
                cell = cells.get((r, c))
                uu.append(math.nan if cell is None else cell[0])
                vv.append(math.nan if cell is None else cell[1])
        u.append(uu)
        v.append(vv)
    times = [(t0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in range(hours)]
    return F.GridSeries(times=times, lats=lats, lons=lons, u=u, v=v)


def test_current_series_comes_from_the_nearest_water_cell():
    grid = grid_series({(0, 0): (0.1, 0.0), (1, 0): (0.3, 0.4)})  # (1, 1) nearest, but land
    series = F.current_series(grid, 12.08, -68.34)
    assert (series.lat, series.lon) == (12.0833, -68.4167)
    assert series.values["u"][0] == pytest.approx(0.3)
    assert series.step_hours == 1


def test_current_series_all_land_is_none():
    assert F.current_series(grid_series({}), 12.08, -68.34) is None


# --- daily calls -----------------------------------------------------------------------------

T0 = datetime(2026, 12, 2, tzinfo=UTC)
NOW = datetime(2026, 12, 2, 6, tzinfo=UTC)
# longitude 0: the window is 08:00-17:00 UTC; six days, to test how sources cover days
WINDOWS = F.day_windows(NOW, 0.0, days=6)
# A point 300 m off a coast that runs north-south, land to the east (Bonaire's lee).
LEE_FETCH = [X.FETCH_CAP_M if b == 0 or b >= 180 else 300.0 for b in range(0, 360, 10)]
CALM = {"wind": (5, 90), "waves": (0.3, 6, 90), "current": 0.1}


def hourly(days: int, step: int = 1, end: datetime | None = None):
    times = [T0 + timedelta(hours=h) for h in range(0, 24 * days, step)]
    return [t for t in times if end is None or t <= end]


def wind_series(times, at=lambda t: CALM["wind"], step=1):
    u, v = [], []
    for t in times:
        kn, frm = at(t)
        s, rad = kn * KN, math.radians(frm)
        u.append(-s * math.sin(rad))
        v.append(-s * math.cos(rad))
    return F.Series(times=times, values={"ugrd10m": u, "vgrd10m": v}, lat=0, lon=0, step_hours=step)


def wave_series(times, at=lambda t: CALM["waves"]):
    rows = [at(t) for t in times]
    values = {
        "Thgt": [r[0] for r in rows],
        "Tper": [r[1] for r in rows],
        "Tdir": [r[2] for r in rows],
    }
    return F.Series(times=times, values=values, lat=0, lon=0, step_hours=1)


def current_series(times, at=lambda t: CALM["current"]):
    speeds = [at(t) for t in times]
    return F.Series(
        times=times, values={"u": speeds, "v": [0.0] * len(times)}, lat=0, lon=0, step_hours=1
    )


def calm(days=6):
    times = hourly(days)
    return {
        "wind": wind_series(times),
        "waves": wave_series(times),
        "current": current_series(times),
    }


def test_the_worst_hour_counts_by_level_then_value():
    def wind(t):
        if t.hour == 10:
            return (19, 90)  # strong but offshore here: level 1
        if t.hour == 14:
            return (14, 270)  # lighter but onshore: level 2
        return (5, 90)

    series = calm()
    series["wind"] = wind_series(hourly(6), wind)
    day = F.daily(WINDOWS, series, LEE_FETCH, {})[0]
    w = day["factors"]["wind"]
    assert w["level"] == 2
    assert w["exposure"] == "onshore"
    assert w["time"] == "2026-12-02T14:00:00Z"
    assert w["speed_ms"] == pytest.approx(14 * KN, abs=0.01)
    assert w["from_deg"] == 270
    assert w["from_compass"] == "W"


def test_only_hours_in_the_window_count_and_its_ends_are_in():
    def wind(t):
        return (30, 270) if t.hour in (7, 18) else (5, 90)

    series = calm()
    series["wind"] = wind_series(hourly(6), wind)
    assert F.daily(WINDOWS, series, LEE_FETCH, {})[0]["factors"]["wind"]["level"] == 1

    series["wind"] = wind_series(hourly(6), lambda t: (30, 270) if t.hour == 17 else (5, 90))
    assert F.daily(WINDOWS, series, LEE_FETCH, {})[0]["factors"]["wind"]["level"] == 4


def test_the_day_is_its_worst_factor_and_reasons_go_worst_first():
    series = {
        "wind": wind_series(hourly(6), lambda t: (14, 270)),
        "waves": wave_series(hourly(6), lambda t: (1.3, 7, 270)),
        "current": current_series(hourly(6)),
    }
    day = F.daily(WINDOWS, series, LEE_FETCH, {})[0]
    assert day["date"] == "2026-12-02"
    assert day["level"] == 3
    assert day["label"] == "Expect to self-rescue"
    assert [r["factor"] for r in day["reasons"]] == ["waves", "wind", "current"]
    assert [r["level"] for r in day["reasons"]] == [3, 2, 1]
    assert day["reasons"][0]["notes"] == ["rolling in here"]
    assert day["reasons"][1]["notes"] == ["onshore here"]
    assert day["reasons"][2]["notes"] == []
    assert day["window"] == {"start": "2026-12-02T08:00:00Z", "end": "2026-12-02T17:00:00Z"}


def test_waves_from_the_land_side_are_blocked():
    series = calm()
    series["waves"] = wave_series(hourly(6), lambda t: (1.5, 7, 67.5))
    day = F.daily(WINDOWS, series, LEE_FETCH, {})[0]
    waves = day["factors"]["waves"]
    assert waves["level"] == 1
    assert waves["exposure"] == "offshore"
    assert waves["from_compass"] == "ENE"
    assert waves["height_m"] == 1.5 and waves["period_s"] == 7
    assert next(r for r in day["reasons"] if r["factor"] == "waves")["notes"] == [
        "blocked by land here"
    ]


def test_a_long_period_swell_says_so():
    series = calm()
    series["waves"] = wave_series(hourly(6), lambda t: (0.8, 12, 270))
    day = F.daily(WINDOWS, series, LEE_FETCH, {})[0]
    assert day["factors"]["waves"]["level"] == 3
    assert "long-period swell" in day["reasons"][0]["notes"]


def test_without_an_exposure_wind_counts_as_onshore_and_says_so():
    series = calm()
    series["wind"] = wind_series(hourly(6), lambda t: (14, 90))
    day = F.daily(WINDOWS, series, None, {})[0]
    assert day["factors"]["wind"]["level"] == 2
    assert day["factors"]["wind"]["exposure"] == "unknown"
    assert day["reasons"][0]["notes"] == ["exposure unknown, counted as onshore"]


def test_current_factor_fields():
    series = calm()
    series["current"] = current_series(hourly(6), lambda t: 0.6)
    current = F.daily(WINDOWS, series, LEE_FETCH, {})[0]["factors"]["current"]
    assert current["level"] == 3  # 0.6 m/s is 1.17 kn
    assert current["speed_ms"] == pytest.approx(0.6)
    assert current["toward_deg"] == 90


def test_only_days_every_source_covers():
    series = calm()
    series["wind"] = wind_series(hourly(3), step=1)  # ends 23:00 on day 3
    days = F.daily(WINDOWS, series, LEE_FETCH, {})
    assert [d["date"] for d in days] == ["2026-12-02", "2026-12-03", "2026-12-04"]


def test_a_coarser_source_covers_a_day_up_to_its_last_step():
    end = datetime(2026, 12, 5, 15, tzinfo=UTC)  # 3-hourly: 15:00 is the last step before 17:00
    series = calm()
    series["wind"] = wind_series(hourly(6, step=3, end=end), step=3)
    assert len(F.daily(WINDOWS, series, LEE_FETCH, {})) == 4
    series["wind"] = wind_series(hourly(6, end=end))  # hourly to 15:00: 16:00 and 17:00 missing
    assert len(F.daily(WINDOWS, series, LEE_FETCH, {})) == 3


def test_days_one_to_three_are_confident():
    days = F.daily(WINDOWS, calm(), LEE_FETCH, {})
    assert len(days) == 6
    assert [d["confidence"] for d in days] == ["confident"] * 3 + ["less certain"] * 3


def test_a_missing_source_leaves_its_factor_out():
    series = calm()
    series["waves"] = None
    series["current"] = None
    days = F.daily(WINDOWS, series, LEE_FETCH, {})
    assert len(days) == 6
    assert set(days[0]["factors"]) == {"wind"}


def test_no_source_no_days():
    assert F.daily(WINDOWS, {"wind": None, "waves": None, "current": None}, LEE_FETCH, {}) == []


def test_franks_yardstick_adds_a_reason_but_not_a_level():
    series = calm()
    series["waves"] = wave_series(hourly(6), lambda t: (0.5, 6, 270))
    series["current"] = current_series(hourly(6), lambda t: 0.2)
    logged = {"wave_height_m": 0.4, "current_speed_ms": 0.15}
    day = F.daily(WINDOWS, series, LEE_FETCH, logged)[0]
    notes = {r["factor"]: r["notes"] for r in day["reasons"]}
    assert "rougher than any dive you've logged" in notes["waves"]
    assert "stronger than any dive you've logged" in notes["current"]
    assert day["level"] == 1


def test_the_yardstick_skips_waves_that_land_blocks():
    series = calm()
    series["waves"] = wave_series(hourly(6), lambda t: (1.5, 7, 90))
    day = F.daily(WINDOWS, series, LEE_FETCH, {"wave_height_m": 0.4})[0]
    notes = {r["factor"]: r["notes"] for r in day["reasons"]}
    assert notes["waves"] == ["blocked by land here"]


# --- Bonaire, recorded: the same wind and sea on the lee and the windward shore -------------


def recorded_tile(z, x, y):
    return (FIXTURES / "tiles" / f"{z}-{x}-{y}.pbf").read_bytes()


def bonaire_days(point):
    session = OutlookSession(RECORDED)
    now = datetime(2026, 12, 2, 15, tzinfo=UTC)
    windows = F.day_windows(now, point[1])
    start = windows[0].start
    series = {
        "wind": F.read_series(session, F.WIND, *point, start)[0],
        "waves": F.read_series(session, F.WAVES, *point, start)[0],
        "current": None,
    }
    fetch = X.compute(*point, "shore", recorded_tile)["fetch_m"]
    return F.daily(windows, series, fetch, {})


def test_bonaire_lee_is_calmer_than_the_windward_shore_under_the_same_trades():
    lee, windward = bonaire_days(LEE), bonaire_days(WINDWARD)
    assert [d["date"] for d in lee] == [d["date"] for d in windward]
    assert len(lee) == 3  # the horizon (ADR 0050); the recorded waves run to 2026-12-08
    assert lee[0]["level"] == 1
    assert windward[0]["level"] >= 2
    assert lee[0]["factors"]["wind"]["exposure"] == "offshore"
    assert windward[0]["factors"]["wind"]["exposure"] == "onshore"
    assert all(a["level"] <= b["level"] for a, b in zip(lee, windward, strict=True))
