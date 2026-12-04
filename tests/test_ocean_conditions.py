"""Point conditions: compute, store per dive, routes and the capture CLI."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest
from test_ocean_erddap import FakeSession

from thermocline.ocean import particles
from thermocline.ocean.conditions import compute_conditions, current_from_uv
from thermocline.ocean.erddap import FetchError

LAT, LON = 25.0, -80.3
DAY = date(2025, 6, 15)

ALL_ROUTES = {
    "jplMURSST41": "mur_sst",
    "nesdisVHNnoaaSNPPnoaa20chlaGapfilledDaily": "chla_gapfilled",
    "nesdisNPPN20S3AkdSCIDINEOFDaily": "kd490_gapfilled",
    "NWW3_Global_Best": "waves",
    "nesdisSSH1day": "currents",
    "noaacrwdhwDaily": "dhw",
    "noaacrwbaa7dDaily": "baa",
    "noaacrwhotspotDaily": "hotspot",
}
MEASUREMENTS = {
    "sst_c",
    "current_speed_ms",
    "current_dir_deg",
    "chlorophyll_mg_m3",
    "kd490_per_m",
    "wave_height_m",
    "moon_phase",
    "moon_illumination",
    "dhw_c_weeks",
    "bleaching_alert",
}
CONDITIONS_KEYS = MEASUREMENTS | {"dive_id", "captured_at", "sources"}


def compute(routes=None, day=DAY, when=None):
    session = FakeSession(ALL_ROUTES if routes is None else routes)
    result = compute_conditions(LAT, LON, day, when=when, session=session, sleep=lambda s: None)
    return result, session


# --- compute_conditions ---------------------------------------------------------------


def test_every_value_from_its_dataset():
    cond, session = compute()
    assert set(cond) == MEASUREMENTS | {"sources"}
    assert cond["sst_c"] == pytest.approx(28.878)
    assert cond["chlorophyll_mg_m3"] == pytest.approx(0.1)
    assert cond["kd490_per_m"] == pytest.approx(0.0332)
    assert cond["wave_height_m"] == pytest.approx(0.55)
    assert cond["dhw_c_weeks"] == 0
    assert cond["bleaching_alert"] == "No Stress"
    assert cond["current_speed_ms"] > 0
    assert 0 <= cond["current_dir_deg"] < 360
    assert 0 <= cond["moon_phase"] < 1 and 0 <= cond["moon_illumination"] <= 1
    # One request per dataset, one after another.
    assert sorted(session.datasets()) == sorted(ALL_ROUTES)


def test_sources_record_dataset_date_and_url():
    cond, session = compute()
    src = cond["sources"]
    assert set(src) == MEASUREMENTS
    assert src["sst_c"]["dataset"] == "jplMURSST41"
    assert src["sst_c"]["date_used"] == "2025-06-15"
    assert src["sst_c"]["url"] in session.calls
    assert src["current_speed_ms"]["dataset"] == "nesdisSSH1day"
    assert src["wave_height_m"]["dataset"] == "NWW3_Global_Best"
    assert src["bleaching_alert"]["dataset"] == "noaacrwbaa7dDaily"
    assert src["moon_phase"]["url"] is None
    assert json.dumps(src)  # storable as sources_json


def test_moon_uses_the_given_instant():
    cond, _ = compute(day=date(2025, 3, 14), when=datetime(2025, 3, 14, 6, 55))
    assert cond["moon_phase"] == pytest.approx(0.5, abs=0.01)
    assert cond["moon_illumination"] > 0.995


def test_a_failed_value_is_null_with_the_reason_and_the_rest_still_arrive():
    routes = dict(ALL_ROUTES, jplMURSST41="error_transient_503")
    cond, _ = compute(routes)
    assert cond["sst_c"] is None
    reason = cond["sources"]["sst_c"]["reason"]
    assert "503" in reason
    assert "noaacrwsstDaily" in reason  # the CoralTemp fallback was tried too
    assert cond["chlorophyll_mg_m3"] == pytest.approx(0.1)


def test_falls_back_to_the_next_dataset():
    routes = dict(
        ALL_ROUTES,
        nesdisVHNnoaaSNPPnoaa20chlaGapfilledDaily="error_transient_503",
        erdMH1chla1day_R2022NRT="chla_modis_nrt",
    )
    cond, _ = compute(routes)
    assert cond["chlorophyll_mg_m3"] == pytest.approx(0.0641)
    src = cond["sources"]["chlorophyll_mg_m3"]
    assert src["dataset"] == "erdMH1chla1day_R2022NRT"
    assert [t["dataset"] for t in src["tried"]][:2] == [
        "nesdisVHNnoaaSNPPnoaa20chlaGapfilledDaily",
        "nesdisVHNnoaa20chlaDaily",
    ]


def test_dates_before_every_dataset_make_no_requests():
    cond, session = compute(day=date(1980, 1, 1))
    assert session.calls == []
    assert {k for k, v in cond.items() if v is not None} == {
        "moon_phase",
        "moon_illumination",
        "sources",
    }
    assert "before" in cond["sources"]["sst_c"]["reason"]


def test_bleaching_alert_falls_back_to_dhw_and_hotspot_without_baa():
    routes = {k: v for k, v in ALL_ROUTES.items() if k != "noaacrwbaa7dDaily"}
    cond, _ = compute(routes)
    assert cond["bleaching_alert"] == "No Stress"  # HotSpot <= 0 at this cell
    assert cond["sources"]["bleaching_alert"]["inputs"]["baa"] is None


def test_bleaching_alert_is_null_when_nothing_answers():
    routes = {
        k: v
        for k, v in ALL_ROUTES.items()
        if k not in ("noaacrwbaa7dDaily", "noaacrwdhwDaily", "noaacrwhotspotDaily")
    }
    cond, _ = compute(routes)
    assert cond["bleaching_alert"] is None
    assert cond["dhw_c_weeks"] is None
    assert "reason" in cond["sources"]["bleaching_alert"]


@pytest.mark.parametrize(
    "u, v, direction",
    [(0.0, 1.0, 0.0), (1.0, 0.0, 90.0), (0.0, -1.0, 180.0), (-1.0, 0.0, 270.0)],
)
def test_current_direction_is_where_the_water_goes(u, v, direction):
    speed, toward = current_from_uv(u, v)
    assert speed == pytest.approx(1.0)
    assert toward == pytest.approx(direction)


# --- routes -------------------------------------------------------------------------


@pytest.fixture
def online(app):
    """Network 'on', but every request answered by recorded fixtures."""
    session = FakeSession(ALL_ROUTES)
    app.config.update(
        NETWORK_ENABLED=True,
        OCEAN_HTTP_SESSION=session,
        OCEAN_REQUEST_DELAY_S=0,
        OCEAN_CAPTURE_DELAY_S=0,
    )
    return session


def test_live_conditions_need_the_network(client):
    resp = client.get("/api/conditions?lat=25&lon=-80.3&date=2025-06-15")
    assert resp.status_code == 503
    assert resp.get_json() == {"error": "network disabled"}


@pytest.mark.parametrize(
    "query",
    ["lon=-80.3&date=2025-06-15", "lat=95&lon=0", "lat=x&lon=0", "lat=1&lon=0&date=15/06/2025"],
)
def test_live_conditions_reject_bad_input(client, online, query):
    assert client.get(f"/api/conditions?{query}").status_code == 400


def test_live_conditions(client, online):
    resp = client.get("/api/conditions?lat=25&lon=-80.3&date=2025-06-15")
    assert resp.status_code == 200
    body = resp.get_json()
    assert set(body) == CONDITIONS_KEYS
    assert body["dive_id"] is None
    assert body["sst_c"] == pytest.approx(28.878)
    assert body["sources"]["sst_c"]["dataset"] == "jplMURSST41"


def test_capture_for_a_missing_dive_is_404(client, online):
    assert client.post("/api/dives/999/conditions").status_code == 404


def test_capture_without_a_site_is_409(client, online, make_dive):
    dive = make_dive()
    resp = client.post(f"/api/dives/{dive}/conditions")
    assert resp.status_code == 409
    assert "error" in resp.get_json()


def test_capture_needs_the_network(client, make_site, make_dive):
    dive = make_dive(site_id=make_site())
    assert client.post(f"/api/dives/{dive}/conditions").status_code == 503


def test_capture_stores_and_get_returns_it(client, online, make_site, make_dive, conn):
    dive = make_dive(site_id=make_site(lat=LAT, lon=LON), start_local="2025-06-15T10:30:00")
    assert client.get(f"/api/dives/{dive}/conditions").status_code == 404

    resp = client.post(f"/api/dives/{dive}/conditions")
    assert resp.status_code == 201
    created = resp.get_json()
    assert set(created) == CONDITIONS_KEYS
    assert created["dive_id"] == dive
    assert created["sst_c"] == pytest.approx(28.878)
    assert created["sources"]["sst_c"]["date_used"] == "2025-06-15"

    row = conn.execute("SELECT * FROM conditions_snapshot WHERE dive_id = ?", (dive,)).fetchone()
    assert row["sst_c"] == pytest.approx(28.878)
    assert json.loads(row["sources_json"])["sst_c"]["dataset"] == "jplMURSST41"

    stored = client.get(f"/api/dives/{dive}/conditions")
    assert stored.status_code == 200
    assert stored.get_json() == created


def test_capturing_again_replaces_the_snapshot(client, online, make_site, make_dive):
    dive = make_dive(site_id=make_site(lat=LAT, lon=LON), start_local="2025-06-15T10:30:00")
    client.post(f"/api/dives/{dive}/conditions")
    online.routes["jplMURSST41"] = "error_transient_503"
    again = client.post(f"/api/dives/{dive}/conditions")
    assert again.status_code == 201
    assert again.get_json()["sst_c"] is None
    assert client.get(f"/api/dives/{dive}/conditions").get_json()["sst_c"] is None


def test_get_conditions_for_a_missing_dive_is_404(client):
    assert client.get("/api/dives/999/conditions").status_code == 404


# --- CLI ----------------------------------------------------------------------------


def test_capture_missing_fills_only_dives_with_a_site_and_no_snapshot(
    runner, online, make_site, make_dive, conn
):
    site = make_site(lat=LAT, lon=LON)
    todo = make_dive(site_id=site, start_local="2025-06-15T09:00:00")
    done = make_dive(site_id=site, start_local="2025-06-16T09:00:00")
    make_dive(start_local="2025-06-17T09:00:00")  # no site
    conn.execute(
        "INSERT INTO conditions_snapshot (user_id, dive_id, sst_c) VALUES (1, ?, 20.0)", (done,)
    )
    conn.commit()

    result = runner.invoke(args=["capture-conditions", "--missing"])
    assert result.exit_code == 0, result.output
    assert "captured 1" in result.output

    rows = dict(conn.execute("SELECT dive_id, sst_c FROM conditions_snapshot").fetchall())
    assert rows[todo] == pytest.approx(28.878)
    assert rows[done] == 20.0  # untouched
    assert len(rows) == 2


def test_capture_missing_with_nothing_to_do(runner, online):
    result = runner.invoke(args=["capture-conditions", "--missing"])
    assert result.exit_code == 0
    assert "captured 0" in result.output


def test_capture_cli_needs_the_network(runner, make_site, make_dive):
    make_dive(site_id=make_site())
    result = runner.invoke(args=["capture-conditions", "--missing"])
    assert result.exit_code != 0
    assert "network disabled" in result.output


def test_requests_are_spaced_out():
    pauses = []
    session = FakeSession(ALL_ROUTES)
    compute_conditions(LAT, LON, DAY, session=session, sleep=pauses.append, delay=0.5)
    assert pauses == [0.5] * (len(session.calls) - 1)


def test_values_are_rounded_to_their_precision():
    cond, _ = compute()
    for field, places in (("sst_c", 3), ("chlorophyll_mg_m3", 4), ("kd490_per_m", 4)):
        assert cond[field] == round(cond[field], places)


# --- currents from Copernicus Marine (ADR 0048) -----------------------------------------

NAN = float("nan")
DIVE_START = datetime(2025, 6, 15, 13, 20)  # wall clock; longitude -80.3 is nautical UTC-5


def grid(u, v, lats=(24.95, 25.0333, 25.1167), lons=(-80.3833, -80.3, -80.2167)):
    return particles.Grid(time="2025-06-15T18:00:00Z", lats=list(lats), lons=list(lons), u=u, v=v)


class FakeCopernicus:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, bbox, when):
        self.calls.append((bbox, when))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def compute_with(reader, day=DAY, when=DIVE_START, routes=None):
    session = FakeSession(ALL_ROUTES if routes is None else routes)
    cond = compute_conditions(
        LAT, LON, day, when=when, session=session, sleep=lambda s: None, copernicus_currents=reader
    )
    return cond, session


def test_currents_come_from_copernicus_at_the_dive_hour_and_nearest_water():
    # 3 x 3 cells; the nearest (25.0333, -80.3) is land, so the next nearest water cell answers
    u = [0.0] * 9
    v = [0.0] * 9
    u[4] = v[4] = NAN  # the centre cell is land
    u[1], v[1] = 0.3, 0.4  # (24.95, -80.3): 0.05 degrees south, the nearest water
    u[3], v[3] = 1.0, 1.0  # (25.0333, -80.3833): 0.075 degrees west
    reader = FakeCopernicus(grid(u, v))
    cond, session = compute_with(reader)
    assert cond["current_speed_ms"] == pytest.approx(0.5)
    assert cond["current_dir_deg"] == pytest.approx(36.9, abs=0.1)
    src = cond["sources"]["current_speed_ms"]
    assert src["dataset"] == particles.CURRENTS.dataset
    assert src["time_used"] == "2025-06-15T18:00:00Z" and src["date_used"] == "2025-06-15"
    assert (src["lat"], src["lon"]) == (24.95, -80.3)
    assert "Copernicus" in src["note"] and "nautical" in src["note"]
    assert cond["sources"]["current_dir_deg"] == src
    # asked once, around the site, at the dive's start in UTC (13:20 at UTC-5 -> 18:00)
    ((bbox, when),) = reader.calls
    w, s, e, n = bbox
    assert w < LON < e and s < LAT < n and e - w <= 0.5 and n - s <= 0.5
    assert when.isoformat() == "2025-06-15T18:00:00+00:00"
    assert "nesdisSSH1day" not in session.datasets()


def test_copernicus_failing_falls_back_to_nesdis_and_says_why():
    cond, _ = compute_with(FakeCopernicus(FetchError("Copernicus Marine: TimeoutError")))
    src = cond["sources"]["current_speed_ms"]
    assert src["dataset"] == "nesdisSSH1day" and cond["current_speed_ms"] > 0
    assert src["tried"][0]["dataset"] == particles.CURRENTS.dataset
    assert "TimeoutError" in src["tried"][0]["reason"]


def test_no_model_water_near_the_site_falls_back_to_nesdis():
    cond, _ = compute_with(FakeCopernicus(grid([NAN] * 9, [NAN] * 9)))
    src = cond["sources"]["current_speed_ms"]
    assert src["dataset"] == "nesdisSSH1day"
    assert "no model water" in src["tried"][0]["reason"]


def test_dives_before_the_copernicus_model_use_nesdis():
    reader = FakeCopernicus(grid([0.1] * 9, [0.1] * 9))
    early = date(2021, 3, 1)
    cond, _ = compute_with(reader, day=early, when=datetime(2021, 3, 1, 10, 0))
    assert reader.calls == []
    assert cond["sources"]["current_speed_ms"]["dataset"] == "nesdisSSH1day"


def test_capture_reads_copernicus_with_the_login_in_the_config(
    client, online, app, make_site, make_dive
):
    calls = []

    def opener(src, bbox, when, *, username, password):
        calls.append((src.id, when, username, password))
        return grid([0.2] * 9, [0.0] * 9)

    app.config.update(
        OCEAN_CMEMS_OPEN=opener,
        COPERNICUSMARINE_SERVICE_USERNAME="diver@example.org",
        COPERNICUSMARINE_SERVICE_PASSWORD="not-a-real-password",
    )
    dive = make_dive(site_id=make_site(lat=LAT, lon=LON), start_local="2025-06-15T13:20:00")
    body = client.post(f"/api/dives/{dive}/conditions").get_json()
    assert body["current_speed_ms"] == pytest.approx(0.2)
    assert body["sources"]["current_speed_ms"]["dataset"] == particles.CURRENTS.dataset
    assert calls == [
        (
            "currents",
            datetime(2025, 6, 15, 18, tzinfo=UTC),
            "diver@example.org",
            "not-a-real-password",
        )
    ]
    assert "nesdisSSH1day" not in online.datasets()


# --- inland water: no wave height from the nearest sea cell -------------------------------


def test_an_inland_site_gets_no_wave_height():
    # Blue Grotto and Devil's Den (Florida springs) got a wave height from WaveWatch III's
    # nearest 0.5 degree cell, open sea about 50 km away. Both sea-temperature products are
    # gap-free, so no value within reach of either means no sea at the site.
    routes = {**ALL_ROUTES, "jplMURSST41": "mur_sst_land", "noaacrwsstDaily": "mur_sst_land"}
    cond, session = compute(routes)
    assert cond["sst_c"] is None and cond["wave_height_m"] is None
    src = cond["sources"]["wave_height_m"]
    assert src["dataset"] is None and "inland" in src["reason"]
    assert "NWW3_Global_Best" not in session.datasets()


def test_a_sea_temperature_outage_still_asks_for_waves():
    failed = {
        **ALL_ROUTES,
        "jplMURSST41": "error_transient_503",
        "noaacrwsstDaily": "error_transient_503",
    }
    cond, _ = compute(failed)
    assert cond["sst_c"] is None
    assert cond["wave_height_m"] == pytest.approx(0.55)


def test_sea_temperature_not_out_yet_is_not_inland():
    # a dive newer than the sea-temperature products is not an inland dive
    late = {**ALL_ROUTES, "jplMURSST41": "error_after_end", "noaacrwsstDaily": "error_after_end"}
    cond, _ = compute(late)
    assert cond["wave_height_m"] == pytest.approx(0.55)
