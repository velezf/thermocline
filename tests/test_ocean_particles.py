"""Particle fields for the map's animated wind (and later currents): GET /api/particles/<field>.

gfs_wind_caribbean.csv is a live PacIOOS ERDDAP answer (2026-12-01, 21:00 UTC slot, a 3 x 3
corner of the Caribbean at 1 degree), the same CSV shape as the global request.
"""

import base64
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
import requests

FIXTURES = Path(__file__).parent / "fixtures" / "ocean"
CSV = (FIXTURES / "gfs_wind_caribbean.csv").read_text()


def response(status, text):
    resp = requests.Response()
    resp.status_code = status
    resp._content = text.encode()
    return resp


class FakeSession:
    def __init__(self, status=200, text=CSV, fail=None):
        self.status, self.text, self.fail = status, text, fail
        self.urls = []

    def get(self, url, **kw):
        self.urls.append(url)
        if self.fail:
            raise self.fail
        return response(self.status, self.text)


@pytest.fixture
def online(app):
    session = FakeSession()
    app.config.update(NETWORK_ENABLED=True, OCEAN_HTTP_SESSION=session)
    return session


# ---------------------------------------------------------------- the pure parts


def test_wind_slot_is_the_3_hour_step_at_or_before_now():
    from thermocline.ocean.particles import WIND, slot

    assert slot(WIND, datetime(2026, 12, 1, 21, 59, tzinfo=UTC)) == datetime(
        2026, 12, 1, 21, tzinfo=UTC
    )
    assert slot(WIND, datetime(2026, 12, 2, 0, 30, tzinfo=UTC)) == datetime(
        2026, 12, 2, 0, tzinfo=UTC
    )
    assert slot(WIND, datetime(2026, 12, 1, 2, 59, tzinfo=UTC)) == datetime(
        2026, 12, 1, 0, tzinfo=UTC
    )


def test_wind_asks_pacioos_for_both_components_at_1_degree_over_the_globe():
    from thermocline.ocean.particles import WIND, grid_url

    url = unquote(grid_url(WIND, datetime(2026, 12, 1, 21, tzinfo=UTC)))
    assert url.startswith("https://pae-paha.pacioos.hawaii.edu/erddap/griddap/ncep_global.csv?")
    for var in ("ugrd10m", "vgrd10m"):
        assert f"{var}[(2026-12-01T21:00:00Z)][(-90.0):2:(90.0)][(0.0):2:(359.5)]" in url


def test_parse_reads_the_erddap_csv_into_a_south_up_west_east_grid():
    from thermocline.ocean.particles import parse_csv

    grid = parse_csv(CSV)
    assert grid.lats == [18.0, 19.0, 20.0] and grid.lons == [278.0, 279.0, 280.0]
    assert grid.time == "2026-12-01T21:00:00Z"
    # row-major, south row first: (18, 278) then (18, 279) ...
    assert grid.u[0] == pytest.approx(-5.217466) and grid.v[0] == pytest.approx(-1.9596436)
    assert grid.u[-1] == pytest.approx(-2.9674659)  # (20, 280)


def test_parse_rejects_an_answer_that_is_not_the_grid():
    from thermocline.ocean.erddap import OceanDataError
    from thermocline.ocean.particles import parse_csv

    with pytest.raises(OceanDataError):
        parse_csv('Error {\n code=404;\n message="Not Found";\n}')


def test_encode_quantises_u_and_v_to_bytes_1_to_255_within_one_step():
    from thermocline.ocean.particles import encode, parse_csv

    grid = parse_csv(CSV)
    out = encode(grid)
    assert (out["width"], out["height"]) == (3, 3)
    assert (out["lon0"], out["lat0"], out["dlon"], out["dlat"]) == (278.0, 18.0, 1.0, 1.0)
    raw = base64.b64decode(out["data"])
    assert len(raw) == 2 * 9 and min(raw) >= 1  # byte 0 is kept for "no data"
    du = (out["uMax"] - out["uMin"]) / 254
    dv = (out["vMax"] - out["vMin"]) / 254
    for i, (u, v) in enumerate(zip(grid.u, grid.v, strict=True)):
        assert abs(out["uMin"] + (raw[2 * i] - 1) * du - u) <= du
        assert abs(out["vMin"] + (raw[2 * i + 1] - 1) * dv - v) <= dv


NAN = float("nan")


def test_encode_marks_cells_without_data_with_byte_0():
    from thermocline.ocean.particles import Grid, encode

    grid = Grid(
        time="t", lats=[0.0, 1.0], lons=[0.0, 1.0], u=[1.0, NAN, -1.0, 0.5], v=[0.0, NAN, 2.0, 1.0]
    )
    raw = base64.b64decode(encode(grid)["data"])
    assert (raw[2], raw[3]) == (0, 0)  # the land cell
    assert all(1 <= b <= 255 for i, b in enumerate(raw) if i not in (2, 3))


def test_a_field_with_no_data_at_all_is_an_error():
    from thermocline.ocean.erddap import OceanDataError
    from thermocline.ocean.particles import Grid, encode

    with pytest.raises(OceanDataError):
        encode(Grid(time="t", lats=[0.0], lons=[0.0, 1.0], u=[NAN, NAN], v=[NAN, NAN]))


def test_big_areas_are_thinned_to_at_most_max_cells_a_side():
    from thermocline.ocean.particles import MAX_CELLS, Grid, thin

    n = 400
    grid = Grid(
        time="t",
        lats=[i / 12 for i in range(n)],
        lons=[i / 12 for i in range(n)],
        u=[float(i) for i in range(n * n)],
        v=[0.0] * (n * n),
    )
    small = thin(grid, MAX_CELLS)
    assert len(small.lats) <= MAX_CELLS and len(small.lons) <= MAX_CELLS
    assert len(small.u) == len(small.lats) * len(small.lons)
    assert small.u[1] == grid.u[2]  # every second column kept
    assert thin(small, MAX_CELLS) == small


# ---------------------------------------------------------------- GET /api/particles/<field>


def test_wind_field_route_serves_the_encoded_grid_with_its_time_and_source(client, online):
    body = client.get("/api/particles/wind").get_json()
    assert body["field"] == "wind" and body["units"] == "m/s"
    assert body["time"] == "2026-12-01T21:00:00Z"
    assert "GFS" in body["source"]
    assert (body["width"], body["height"]) == (3, 3)
    assert "ncep_global" in online.urls[0]


def test_wind_field_is_fetched_once_per_slot(client, online):
    client.get("/api/particles/wind")
    client.get("/api/particles/wind")
    assert len(online.urls) == 1


def test_a_past_date_asks_for_noon_utc_that_day(client, online):
    client.get("/api/particles/wind?date=2025-06-18")
    assert "(2025-06-18T12:00:00Z)" in unquote(online.urls[0])


def test_particles_need_the_network(client):
    resp = client.get("/api/particles/wind")
    assert resp.status_code == 503


def test_unknown_field_is_404_and_bad_date_400(client, online):
    assert client.get("/api/particles/tides").status_code == 404
    assert client.get("/api/particles/wind?date=yesterday").status_code == 400


def test_a_failing_service_is_502_with_the_reason(client, app):
    app.config.update(
        NETWORK_ENABLED=True, OCEAN_HTTP_SESSION=FakeSession(fail=requests.ConnectionError("down"))
    )
    resp = client.get("/api/particles/wind")
    assert resp.status_code == 502 and "error" in resp.get_json()


# ---------------------------------------------------------------- in the layer catalogue


def test_wind_particles_are_a_layer_under_wind_following_the_date():
    from thermocline.ocean.layers import build_layers

    today = date(2026, 12, 1)
    now = {lay["id"]: lay for lay in build_layers(None, today=today)}["wind_particles"]
    assert now["type"] == "particles" and now["group"] == "Wind" and now["field"] == "wind"
    assert (
        now["url"] == "/api/particles/wind"
        and now["time"] == "3-hourly"
        and now["date"] == "2026-12-01"
    )
    assert now["default_on"] is False and now["legend"]["unit"] == "m/s"
    assert now["water_only"] is False  # wind blows over land too
    past = {lay["id"]: lay for lay in build_layers(date(2025, 6, 18), today=today)}[
        "wind_particles"
    ]
    assert past["url"] == "/api/particles/wind?date=2025-06-18" and past["date"] == "2025-06-18"
    old = {lay["id"] for lay in build_layers(date(2010, 3, 1), today=today)}
    assert "wind_particles" not in old  # the GFS archive starts in December 2022


# ---------------------------------------------------------------- currents (Copernicus Marine)


def current_grid():
    from thermocline.ocean.particles import Grid

    lats, lons = [19.0, 19.5, 20.0], [-82.0, -81.5, -81.0, -80.5, -80.0]
    u = [0.1 * i for i in range(15)]
    u[7] = NAN  # an island cell
    return Grid(time="2026-12-01T18:00:00Z", lats=lats, lons=lons, u=u, v=[0.05] * 15)


class FakeOpener:
    """Stands in for copernicusmarine.open_dataset: records each ask, answers a small grid."""

    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def __call__(self, src, bbox, when, *, username, password):
        self.calls.append((src.id, bbox, when, username, password))
        if self.fail:
            raise self.fail
        return current_grid()


@pytest.fixture
def copernicus(app):
    opener = FakeOpener()
    app.config.update(
        NETWORK_ENABLED=True,
        OCEAN_CMEMS_OPEN=opener,
        COPERNICUSMARINE_SERVICE_USERNAME="diver@example.org",
        COPERNICUSMARINE_SERVICE_PASSWORD="not-a-real-password",
    )
    return opener


def test_current_slot_is_this_hour_from_the_hourly_model():
    from thermocline.ocean.particles import CURRENTS, slot

    assert CURRENTS.dataset == "cmems_mod_glo_phy_anfc_0.083deg_PT1H-m"
    assert slot(CURRENTS, datetime(2026, 12, 1, 21, 59, tzinfo=UTC)) == datetime(
        2026, 12, 1, 21, tzinfo=UTC
    )


def test_currents_ask_copernicus_for_the_view_rounded_out_to_whole_degrees(client, copernicus):
    body = client.get("/api/particles/currents?bbox=-81.3,19.1,-80.9,19.6").get_json()
    assert body["field"] == "currents" and "Copernicus" in body["source"]
    assert body["time"] == "2026-12-01T18:00:00Z" and (body["width"], body["height"]) == (5, 3)
    field, bbox, when, user, password = copernicus.calls[0]
    assert (field, bbox) == ("currents", (-82.0, 19.0, -80.0, 20.0))
    assert when == when.replace(minute=0, second=0, microsecond=0)  # an hourly model step
    assert (user, password) == ("diver@example.org", "not-a-real-password")


def test_currents_are_cached_per_step_and_area(client, copernicus):
    client.get("/api/particles/currents?bbox=-81.3,19.1,-80.9,19.6")
    client.get("/api/particles/currents?bbox=-81.2,19.2,-80.8,19.7")  # rounds to the same area
    assert len(copernicus.calls) == 1
    client.get("/api/particles/currents?bbox=-70.5,12.0,-68.0,13.0")
    assert len(copernicus.calls) == 2


@pytest.mark.parametrize(
    "query", ["", "?bbox=1,2,3", "?bbox=-120,10,-60,20", "?bbox=-80,10,-79,70"]
)
def test_currents_need_an_area_at_most_40_degrees_across(client, copernicus, query):
    resp = client.get(f"/api/particles/currents{query}")
    assert resp.status_code == 400 and "error" in resp.get_json()
    assert copernicus.calls == []


def test_currents_need_a_copernicus_login(client, app):
    app.config.update(NETWORK_ENABLED=True, OCEAN_CMEMS_OPEN=FakeOpener())
    resp = client.get("/api/particles/currents?bbox=-81,19,-80,20")
    assert resp.status_code == 409 and "Copernicus" in resp.get_json()["error"]


def test_a_copernicus_failure_is_502_without_the_password(client, copernicus, app):
    app.config["OCEAN_CMEMS_OPEN"] = FakeOpener(
        fail=RuntimeError("login refused for not-a-real-password")
    )
    resp = client.get("/api/particles/currents?bbox=-81,19,-80,20")
    assert resp.status_code == 502
    assert "not-a-real-password" not in resp.get_data(as_text=True)


def test_current_particles_join_the_catalogue_only_with_a_login():
    from thermocline.ocean.layers import build_layers

    today = date(2026, 12, 1)
    assert "current_particles" not in {lay["id"] for lay in build_layers(None, today=today)}
    entry = {lay["id"]: lay for lay in build_layers(None, today=today, currents=True)}[
        "current_particles"
    ]
    assert (
        entry["type"] == "particles"
        and entry["group"] == "Currents"
        and entry["field"] == "currents"
    )
    assert entry["regional"] is True and entry["url"] == "/api/particles/currents"
    assert entry["water_only"] is True  # kept to the real coastline (ADR 0046)
    assert (
        entry["time"] == "hourly"
        and entry["legend"]["unit"] == "m/s"
        and entry["default_on"] is False
    )
    past = {lay["id"]: lay for lay in build_layers(date(2025, 6, 18), today=today, currents=True)}
    assert past["current_particles"]["url"] == "/api/particles/currents?date=2025-06-18"
    assert "current_particles" not in {
        lay["id"] for lay in build_layers(date(2022, 1, 1), today=today, currents=True)
    }


def test_the_layer_catalogue_offers_currents_when_the_login_is_set(client, copernicus):
    ids = {lay["id"] for lay in client.get("/api/layers").get_json()}
    assert "current_particles" in ids


def test_particle_legends_say_which_speed_they_show():
    # the page shows currents in knots always and wind in knots for imperial units
    from thermocline.ocean.layers import build_layers

    layers = {lay["id"]: lay for lay in build_layers(None, today=date(2026, 12, 1), currents=True)}
    assert layers["current_particles"]["legend"]["quantity"] == "current_speed"
    assert layers["wind_particles"]["legend"]["quantity"] == "wind_speed"


# --- the Copernicus readers ---------------------------------------------------------------


@pytest.fixture
def toolbox(monkeypatch):
    """A stand-in for the copernicusmarine toolbox: records the request, answers a 2 x 2 grid."""
    import sys
    import types

    import numpy as np
    import xarray as xr

    calls = []

    def open_dataset(**kw):
        calls.append(kw)
        steps = 2 if kw["start_datetime"] != kw["end_datetime"] else 1
        times = np.array(
            ["2026-12-02T15:00:00", "2026-12-02T16:00:00"][:steps], dtype="datetime64[ns]"
        )
        shape = (steps, 1, 2, 2)
        return xr.Dataset(
            {
                "uo": (("time", "depth", "latitude", "longitude"), np.full(shape, 0.3)),
                "vo": (("time", "depth", "latitude", "longitude"), np.full(shape, -0.1)),
            },
            coords={
                "time": times,
                "depth": [0.49402499198913574],
                "latitude": [19.0833, 19.0],
                "longitude": [-81.0, -80.9167],
            },
        )

    monkeypatch.setitem(
        sys.modules, "copernicusmarine", types.SimpleNamespace(open_dataset=open_dataset)
    )
    return calls


def test_copernicus_is_asked_only_for_its_surface_level(toolbox):
    # Asking for 0-1 m made the toolbox warn on every request: the product's only level is
    # 0.494 m (layers.CMEMS_SURFACE, its STAC record).
    from thermocline.ocean.particles import CURRENTS, open_cmems

    when = datetime(2026, 12, 2, 15, tzinfo=UTC)
    grid = open_cmems(CURRENTS, (-81, 19, -80.9, 19.1), when, username="u", password="p")
    (call,) = toolbox
    assert call["minimum_depth"] == call["maximum_depth"] == pytest.approx(0.49402499198913574)
    assert grid.time == "2026-12-02T15:00:00Z" and grid.lats == [19.0, 19.0833]


def test_the_ocean_package_reads_a_time_range_for_the_outlook(toolbox):
    from thermocline.ocean.particles import CURRENTS, open_cmems_range

    start = datetime(2026, 12, 2, 15, tzinfo=UTC)
    series = open_cmems_range(
        CURRENTS, (-81, 19, -80.9, 19.1), start, start.replace(hour=16), username="u", password="p"
    )
    assert series.times == ["2026-12-02T15:00:00Z", "2026-12-02T16:00:00Z"]
    assert series.lats == [19.0, 19.0833] and len(series.u) == 2 and series.u[0] == [0.3] * 4
    assert toolbox[0]["minimum_depth"] == toolbox[0]["maximum_depth"]
