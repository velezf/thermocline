"""ERDDAP griddap point queries, run against recorded responses (no network)."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest
import requests

from thermocline.ocean.erddap import (
    FetchError,
    GridSource,
    NoData,
    build_url,
    point_value,
)

FIXTURES = Path(__file__).parent / "fixtures" / "ocean"
PFEG = "https://coastwatch.pfeg.noaa.gov/erddap"


class FakeResponse:
    def __init__(self, status_code: int, text: str):
        self.status_code = status_code
        self.text = text
        self.ok = 200 <= status_code < 400

    def json(self):
        return json.loads(self.text)


class FakeSession:
    """Stands in for ``requests.Session``: answers by ERDDAP dataset id.

    ``routes`` maps a dataset id to a fixture name (``"mur_sst"`` reads mur_sst.json or
    mur_sst.txt), an exception instance to raise, or a list of those consumed in order.
    Unrouted datasets answer like ERDDAP does when a query has no data.
    """

    def __init__(self, routes: dict | None = None):
        self.routes = {
            k: (list(v) if isinstance(v, list) else v) for k, v in (routes or {}).items()
        }
        self.calls: list[str] = []

    def get(self, url, timeout=None, **kwargs):
        self.calls.append(url)
        dataset = re.search(r"/griddap/([^/.?]+)\.json", url).group(1)
        route = self.routes.get(dataset)
        if isinstance(route, list):
            route = route.pop(0) if len(route) > 1 else route[0]
        if route is None:
            return FakeResponse(
                404,
                'Error {\n    code=404;\n    message="Not Found: Your query produced no '
                'matching results. (unrouted in test)";\n}\n',
            )
        if isinstance(route, Exception):
            raise route
        return fixture_response(route)

    def datasets(self) -> list[str]:
        return [re.search(r"/griddap/([^/.?]+)\.json", u).group(1) for u in self.calls]


def fixture_response(name: str) -> FakeResponse:
    index = json.loads((FIXTURES / "recorded.json").read_text())
    entry = index[name]
    return FakeResponse(entry["status"], (FIXTURES / entry["file"]).read_text())


MUR = GridSource(
    dataset="jplMURSST41",
    variables=("analysed_sst",),
    server=PFEG,
    resolution=0.01,
    start=date(2002, 6, 1),
    cells=3,
    days=1,
)
MODIS_CHLA = GridSource(
    dataset="erdMH1chla1day_R2022NRT",
    variables=("chlorophyll",),
    server=PFEG,
    resolution=0.0416667,
    start=date(2022, 3, 1),
    cells=2,
    days=2,
)
GEOSTROPHIC = GridSource(
    dataset="nesdisSSH1day",
    variables=("ugos", "vgos"),
    server=PFEG,
    resolution=0.25,
    start=date(2017, 2, 13),
    cells=1,
    days=3,
)
DAY = date(2025, 6, 15)


def test_build_url_is_a_percent_encoded_griddap_json_query():
    url = build_url(MUR, 25.0, -80.3, DAY)
    assert url == (
        "https://coastwatch.pfeg.noaa.gov/erddap/griddap/jplMURSST41.json?analysed_sst"
        "%5B(2025-06-14T00:00:00Z):1:(2025-06-16T23:59:59Z)%5D"
        "%5B(24.97):1:(25.03)%5D%5B(-80.33):1:(-80.27)%5D"
    )


def test_build_url_repeats_constraints_per_variable_and_adds_extra_dims():
    src = GridSource(
        dataset="x",
        variables=("a", "b"),
        server=PFEG,
        resolution=0.5,
        start=date(2000, 1, 1),
        cells=1,
        days=0,
        extra_dims="[(0.0)]",
        lon360=True,
    )
    url = build_url(src, 25.0, -80.3, DAY)
    one = (
        "%5B(2025-06-15T00:00:00Z):1:(2025-06-15T23:59:59Z)%5D%5B(0.0)%5D"
        "%5B(24.5):1:(25.5)%5D%5B(279.2):1:(280.2)%5D"
    )
    assert url.endswith(f"x.json?a{one},b{one}")


def test_point_value_picks_the_requested_day_at_the_nearest_cell():
    session = FakeSession({"jplMURSST41": "mur_sst"})
    result = point_value(session, MUR, 25.0, -80.3, DAY)
    assert result.values == {"analysed_sst": pytest.approx(28.878)}
    assert result.date_used == "2025-06-15"
    assert (result.lat, result.lon) == (pytest.approx(25.0), pytest.approx(-80.3))
    assert result.url == session.calls[0]


def test_cloudy_pixel_falls_back_to_the_nearest_clear_cell():
    session = FakeSession({"erdMH1chla1day_R2022NRT": "chla_modis_nrt"})
    result = point_value(session, MODIS_CHLA, 25.0, -80.3, DAY)
    assert result.date_used == "2025-06-15"
    assert result.values["chlorophyll"] == pytest.approx(0.06414807)
    assert result.lat == pytest.approx(25.020832)


def test_land_pixels_give_no_data_with_a_reason():
    session = FakeSession({"jplMURSST41": "mur_sst_land"})
    with pytest.raises(NoData, match="no valid value"):
        point_value(session, MUR, 25.6, -80.75, DAY)


def test_two_variables_come_back_together():
    session = FakeSession({"nesdisSSH1day": "currents"})
    result = point_value(session, GEOSTROPHIC, 24.9, -80.4, DAY)
    assert result.values == {
        "ugos": pytest.approx(0.6174),
        "vgos": pytest.approx(0.5386),
    }
    assert result.date_used == "2025-06-15"


def test_date_before_the_dataset_starts_skips_the_request():
    session = FakeSession({"jplMURSST41": "mur_sst"})
    with pytest.raises(NoData, match="before .*2002-06-01"):
        point_value(session, MUR, 25.0, -80.3, date(1999, 6, 15))
    assert session.calls == []


def test_window_past_the_newest_data_is_retried_up_to_last():
    session = FakeSession({"jplMURSST41": ["error_after_end", "mur_sst"]})
    result = point_value(session, MUR, 25.0, -80.3, DAY)
    assert len(session.calls) == 2
    assert ":1:last%5D" in session.calls[1]
    assert result.values["analysed_sst"] == pytest.approx(28.878)


def test_window_before_the_oldest_data_is_retried_from_index_0():
    session = FakeSession({"jplMURSST41": ["error_before_start", "mur_sst"]})
    point_value(session, MUR, 25.0, -80.3, DAY)
    assert "jplMURSST41.json?analysed_sst%5B0:1:(" in session.calls[1]


def test_nothing_in_range_after_the_retry_is_no_data():
    session = FakeSession({"jplMURSST41": ["error_after_end", "error_after_end"]})
    with pytest.raises(NoData, match="axis maximum"):
        point_value(session, MUR, 25.0, -80.3, DAY)


def test_server_trouble_is_a_fetch_error():
    session = FakeSession({"jplMURSST41": "error_transient_503"})
    with pytest.raises(FetchError, match="503"):
        point_value(session, MUR, 25.0, -80.3, DAY)


def test_connection_failure_is_a_fetch_error():
    session = FakeSession({"jplMURSST41": requests.ConnectionError("boom")})
    with pytest.raises(FetchError, match="boom"):
        point_value(session, MUR, 25.0, -80.3, DAY)


CRW_DHW = GridSource(
    dataset="noaacrwdhwDaily",
    variables=("degree_heating_week",),
    server="https://coastwatch.noaa.gov/erddap",
    resolution=0.05,
    start=date(1985, 3, 25),
    cells=2,
    days=1,
)


def test_html_404_near_today_is_retried_up_to_last():
    # coastwatch.noaa.gov hides ERDDAP's error text behind an HTML 404 page, so a
    # window past the newest day cannot be recognised from the message.
    session = FakeSession({"noaacrwdhwDaily": ["cw_html_404_after_end", "dhw"]})
    point_value(session, CRW_DHW, 25.0, -80.3, date(2026, 11, 28), today=date(2026, 11, 29))
    assert len(session.calls) == 2
    assert ":1:last%5D" in session.calls[1]


def test_html_404_for_an_old_date_is_not_retried():
    session = FakeSession({"noaacrwdhwDaily": "cw_html_404_after_end"})
    with pytest.raises(NoData, match="HTML error page"):
        point_value(session, CRW_DHW, 25.0, -80.3, DAY, today=date(2026, 11, 29))
    assert len(session.calls) == 1
