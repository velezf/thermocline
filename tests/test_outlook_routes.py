"""GET /api/outlook/sites/<id> (docs/api.md, "Dive outlook"; ADR 0050), with recorded
responses and an injected Copernicus reader (no network)."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pytest
from conftest import signed_in
from test_outlook_forecast import RECORDED, FakeResponse, OutlookSession

from thermocline import create_app
from thermocline.db import connect
from thermocline.ocean import particles
from thermocline.outlook import exposure as X
from thermocline.outlook import forecast as F
from thermocline.outlook import levels as L
from thermocline.outlook import service

NOW = datetime(2026, 12, 2, 15, tzinfo=UTC)
LEE = (12.22, -68.356)
WINDWARD = (12.22, -68.195)
KEYS = {"site_id", "generated_at", "exposure", "days", "sources", "missing", "yardstick"}


class CmemsReader:
    """Stands in for the Copernicus time-range reader: a gentle current everywhere."""

    def __init__(self, speed=0.1):
        self.calls = []
        self.speed = speed

    def __call__(self, src, bbox, start, end, *, username, password):
        self.calls.append((src.dataset, bbox, start, end))
        w, s, e, n = bbox
        lats = [s + i * (n - s) / 4 for i in range(5)]
        lons = [w + i * (e - w) / 4 for i in range(5)]
        hours = int((end - start).total_seconds() // 3600) + 1
        times = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in range(hours)]
        u = [[self.speed] * 25 for _ in times]
        v = [[0.0] * 25 for _ in times]
        u[0][12] = math.nan  # the middle cell is land
        for row in u:
            row[12] = math.nan
        return F.GridSeries(times=times, lats=lats, lons=lons, u=u, v=v)


@pytest.fixture
def outlook_app(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    session = OutlookSession(RECORDED)
    reader = CmemsReader()
    app = create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "outlook.sqlite3"),
            "NETWORK_ENABLED": True,
            "AISSTREAM_API_KEY": None,
            "RAPIDAPI_KEY": None,
            "COPERNICUSMARINE_SERVICE_USERNAME": "diver",
            "COPERNICUSMARINE_SERVICE_PASSWORD": "secret",
            "OCEAN_HTTP_SESSION": session,
            "OUTLOOK_CMEMS_SERIES": reader,
        }
    )
    signed_in(app)
    app.test_session, app.test_reader = session, reader
    return app


@pytest.fixture
def oc(outlook_app):
    return outlook_app.test_client()


@pytest.fixture
def db(outlook_app):
    c = connect(outlook_app.config["DATABASE"])
    yield c
    c.close()


def add_site(db, name, lat, lon, kind="shore"):
    cur = db.execute(
        "INSERT INTO site (name, lat, lon, kind) VALUES (?, ?, ?, ?)", (name, lat, lon, kind)
    )
    db.commit()
    return cur.lastrowid


def test_unknown_site_is_404(oc):
    resp = oc.get("/api/outlook/sites/999")
    assert resp.status_code == 404
    assert resp.get_json() == {"error": "site not found"}


def test_network_disabled_is_503(client, make_site):
    site = make_site()
    resp = client.get(f"/api/outlook/sites/{site}")
    assert resp.status_code == 503
    assert resp.get_json() == {"error": "network disabled"}


def test_the_outlook_for_a_lee_shore(oc, db):
    site = add_site(db, "Lee", *LEE)
    resp = oc.get(f"/api/outlook/sites/{site}")
    assert resp.status_code == 200
    body = resp.get_json()
    assert set(body) == KEYS
    assert body["site_id"] == site
    assert body["generated_at"] == "2026-12-02T15:00:00Z"
    assert body["missing"] == []
    exp = body["exposure"]
    assert exp["inland"] is False
    assert exp["text"].startswith("Faces")
    assert len(exp["fetch_m"]) == 36 and exp["bearing_step_deg"] == 10
    assert "OpenStreetMap" in exp["source"]
    days = body["days"]
    assert days[0]["date"] == "2026-12-02"
    assert 1 <= len(days) <= 3  # three days at most (ADR 0050)
    for d in days:
        assert d["label"] == L.LEVELS[d["level"]]
        assert set(d["factors"]) == {"wind", "waves", "current"}
    assert [d["confidence"] for d in days[:3]] == ["confident"] * 3
    assert body["sources"]["waves"]["dataset"] == "NWW3_Global_Best"
    assert body["sources"]["wind"]["dataset"] == "ncep_global"
    assert body["sources"]["current"]["dataset"] == particles.CURRENTS.dataset
    assert body["yardstick"] == {"wave_height_m": None, "current_speed_ms": None}


def test_lee_and_windward_under_the_same_trades(oc, db):
    lee = oc.get(f"/api/outlook/sites/{add_site(db, 'Lee', *LEE)}").get_json()
    windward = oc.get(f"/api/outlook/sites/{add_site(db, 'Windward', *WINDWARD)}").get_json()
    assert lee["days"][0]["level"] < windward["days"][0]["level"]
    assert "blow offshore here" in lee["exposure"]["text"]
    assert "blow onshore here" in windward["exposure"]["text"]


def test_answers_are_kept_for_a_while(oc, db, outlook_app):
    site = add_site(db, "Lee", *LEE)
    first = oc.get(f"/api/outlook/sites/{site}").get_json()
    calls, reads = len(outlook_app.test_session.calls), len(outlook_app.test_reader.calls)
    second = oc.get(f"/api/outlook/sites/{site}").get_json()
    assert second == first
    assert len(outlook_app.test_session.calls) == calls
    assert len(outlook_app.test_reader.calls) == reads


def test_the_exposure_is_stored_and_worked_out_again_after_a_move(oc, db, outlook_app):
    site = add_site(db, "Lee", *LEE)
    oc.get(f"/api/outlook/sites/{site}")
    row = db.execute("SELECT * FROM site_exposure WHERE site_id = ?", (site,)).fetchone()
    assert row is not None and row["inland"] == 0
    session = outlook_app.test_session

    service.clear_cache(outlook_app)
    before = len(session.tile_calls())
    oc.get(f"/api/outlook/sites/{site}")
    assert len(session.tile_calls()) == before  # stored: no tiles fetched

    db.execute("UPDATE site SET lat = ?, lon = ? WHERE id = ?", (*WINDWARD, site))
    db.commit()
    body = oc.get(f"/api/outlook/sites/{site}").get_json()
    assert len(session.tile_calls()) > before
    assert "blow onshore here" in body["exposure"]["text"]


def test_an_inland_site_gets_no_days_and_fetches_nothing(oc, db, outlook_app):
    site = add_site(db, "Devil's Den", 29.408, -82.476, kind="spring")
    body = oc.get(f"/api/outlook/sites/{site}").get_json()
    assert body["days"] == []
    assert body["exposure"]["inland"] is True
    assert body["exposure"]["text"] == X.INLAND_TEXT
    assert outlook_app.test_session.calls == []
    assert outlook_app.test_reader.calls == []


def test_without_a_copernicus_login_the_current_is_left_out(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    app = create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "nologin.sqlite3"),
            "NETWORK_ENABLED": True,
            "COPERNICUSMARINE_SERVICE_USERNAME": None,
            "COPERNICUSMARINE_SERVICE_PASSWORD": None,
            "OCEAN_HTTP_SESSION": OutlookSession(RECORDED),
        }
    )
    signed_in(app)
    c = connect(app.config["DATABASE"])
    site = add_site(c, "Lee", *LEE)
    c.close()
    body = app.test_client().get(f"/api/outlook/sites/{site}").get_json()
    assert body["missing"] == ["current"]
    assert "Copernicus" in body["sources"]["current"]["reason"]
    assert body["days"] and "current" not in body["days"][0]["factors"]


def test_a_failing_source_still_answers_with_the_rest(oc, db, outlook_app):
    outlook_app.test_session.routes["NWW3_Global_Best"] = FakeResponse(503, "busy")
    site = add_site(db, "Lee", *LEE)
    resp = oc.get(f"/api/outlook/sites/{site}")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["missing"] == ["waves"]
    assert "503" in body["sources"]["waves"]["reason"]
    assert body["days"] and set(body["days"][0]["factors"]) == {"wind", "current"}


def test_tiles_that_fail_leave_the_exposure_unknown(oc, db, outlook_app):
    session = outlook_app.test_session
    real_get = session.get

    def no_tiles(url, **kw):
        if url.endswith(".pbf"):
            return FakeResponse(500, "")
        return real_get(url, **kw)

    session.get = no_tiles
    site = add_site(db, "Lee", *LEE)
    body = oc.get(f"/api/outlook/sites/{site}").get_json()
    assert body["exposure"] is None
    assert body["missing"] == ["exposure"]
    assert body["sources"]["exposure"]["reason"]
    assert body["days"][0]["factors"]["wind"]["exposure"] == "unknown"
    assert db.execute("SELECT COUNT(*) FROM site_exposure").fetchone()[0] == 0


def _logged(db, owner, site, n, wave, current):
    dive = db.execute(
        "INSERT INTO dive (user_id, fingerprint, start_local, site_id) "
        "VALUES (?, ?, '2025-06-01T10:00:00', ?)",
        (owner, f"t:{n}", site),
    ).lastrowid
    db.execute(
        "INSERT INTO conditions_snapshot (dive_id, user_id, wave_height_m, current_speed_ms) "
        "VALUES (?, ?, ?, ?)",
        (dive, owner, wave, current),
    )


def test_your_logged_dives_set_the_yardstick(oc, db):
    site = add_site(db, "Windward", *WINDWARD)
    _logged(db, 1, site, 1, 0.5, 0.05)
    db.commit()
    body = oc.get(f"/api/outlook/sites/{site}").get_json()
    assert body["yardstick"] == {"wave_height_m": 0.5, "current_speed_ms": 0.05}
    notes = {r["factor"]: r["notes"] for r in body["days"][0]["reasons"]}
    assert "rougher than any dive you've logged" in notes["waves"]
    assert "stronger than any dive you've logged" in notes["current"]


def test_someone_elses_dives_never_set_your_yardstick(oc, db):
    """The yardstick is personal (ADR 0055), and the outlook cache is kept per diver."""
    site = add_site(db, "Windward", *WINDWARD)
    db.execute("INSERT INTO user (id, name) VALUES (2, 'B')")
    _logged(db, 1, site, 1, 0.5, 0.05)
    _logged(db, 2, site, 2, 3.0, 1.5)
    db.commit()
    body = oc.get(f"/api/outlook/sites/{site}").get_json()
    assert body["yardstick"] == {"wave_height_m": 0.5, "current_speed_ms": 0.05}
