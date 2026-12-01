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


def test_encode_quantises_u_and_v_to_bytes_within_one_step():
    from thermocline.ocean.particles import encode, parse_csv

    grid = parse_csv(CSV)
    out = encode(grid)
    assert (out["width"], out["height"]) == (3, 3)
    assert (out["lon0"], out["lat0"], out["dlon"], out["dlat"]) == (278.0, 18.0, 1.0, 1.0)
    raw = base64.b64decode(out["data"])
    assert len(raw) == 2 * 9
    du = (out["uMax"] - out["uMin"]) / 255
    for i, (u, v) in enumerate(zip(grid.u, grid.v, strict=True)):
        assert abs(out["uMin"] + raw[2 * i] * du - u) <= du
        assert (
            abs(out["vMin"] + raw[2 * i + 1] * (out["vMax"] - out["vMin"]) / 255 - v)
            <= (out["vMax"] - out["vMin"]) / 255
        )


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
    past = {lay["id"]: lay for lay in build_layers(date(2025, 6, 18), today=today)}[
        "wind_particles"
    ]
    assert past["url"] == "/api/particles/wind?date=2025-06-18" and past["date"] == "2025-06-18"
    old = {lay["id"] for lay in build_layers(date(2010, 3, 1), today=today)}
    assert "wind_particles" not in old  # the GFS archive starts in December 2022
