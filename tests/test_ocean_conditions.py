"""Point conditions: compute, store per dive, routes and the capture CLI."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest
from test_ocean_erddap import FakeSession

from thermocline.ocean.conditions import compute_conditions, current_from_uv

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
    "sst_c", "current_speed_ms", "current_dir_deg", "chlorophyll_mg_m3", "kd490_per_m",
    "wave_height_m", "moon_phase", "moon_illumination", "dhw_c_weeks", "bleaching_alert",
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
        "moon_phase", "moon_illumination", "sources",
    }
    assert "before" in cond["sources"]["sst_c"]["reason"]


def test_bleaching_alert_falls_back_to_dhw_and_hotspot_without_baa():
    routes = {k: v for k, v in ALL_ROUTES.items() if k != "noaacrwbaa7dDaily"}
    cond, _ = compute(routes)
    assert cond["bleaching_alert"] == "No Stress"  # HotSpot <= 0 at this cell
    assert cond["sources"]["bleaching_alert"]["inputs"]["baa"] is None


def test_bleaching_alert_is_null_when_nothing_answers():
    routes = {
        k: v for k, v in ALL_ROUTES.items()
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
    conn.execute("INSERT INTO conditions_snapshot (dive_id, sst_c) VALUES (?, 20.0)", (done,))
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
