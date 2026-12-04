"""POST /api/pois/fetch and `flask fetch-pois`: fetch from sources, upsert, report counts."""

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import requests

FIXTURES = Path(__file__).parent / "fixtures" / "pois"
KEY_LARGO = [-80.45, 24.95, -80.25, 25.15]


def load(name):
    return json.loads((FIXTURES / name).read_text())


def response(status, body):
    resp = requests.Response()
    resp.status_code = status
    resp._content = (json.dumps(body) if isinstance(body, dict) else body).encode()
    return resp


NOAA_PAGES = {
    ("enc_approach", "39"): "noaa_approach_wreck_p2.json",  # final page (no more)
    ("enc_approach", "36"): "noaa_approach_obstruction_p2.json",
    ("enc_coastal", "33"): "noaa_coastal_wreck_keys.json",
    ("enc_coastal", "30"): "noaa_coastal_obstruction_keys.json",
}


class FakeSession:
    """Routes by host to recorded/handwritten fixtures; ``fail`` makes a host error."""

    def __init__(self, fail=(), overpass="overpass_keylargo.json"):
        self.fail = set(fail)
        self.overpass = overpass
        self.calls = []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        host = urlsplit(url).netloc
        if host in self.fail:
            raise requests.ConnectionError(f"cannot reach {host}")
        if host == "overpass-api.de":
            return response(200, load(self.overpass))
        if host == "query.wikidata.org":
            return response(200, load("wikidata_keylargo.json"))
        if host == "encdirect.noaa.gov":
            parts = urlsplit(url).path.split("/")
            return response(200, load(NOAA_PAGES[(parts[-4], parts[-2])]))
        if host == "world-scuba-diving-sites-api.p.rapidapi.com":
            resp = response(200, load("thediveapi_cayman.json"))
            resp.headers.update(
                {"x-ratelimit-requests-remaining": "19", "x-ratelimit-requests-limit": "20"}
            )
            return resp
        if host == "world-dive-centres-api.p.rapidapi.com":
            resp = response(200, load("divecentres_cayman.json"))
            resp.headers.update(
                {
                    "x-ratelimit-requests-remaining": "18",
                    "x-ratelimit-requests-limit": "20",
                    "x-ratelimit-requests-reset": "2678157",
                }
            )
            return resp
        raise AssertionError(f"unexpected host {host}")


@pytest.fixture
def online(app):
    """Network allowed, but every request goes to the fake session."""
    session = FakeSession()
    app.config["NETWORK_ENABLED"] = True
    app.config["POIS_SESSION"] = session
    return session


def count(conn, source=None):
    if source:
        return conn.execute("SELECT count(*) FROM poi WHERE source = ?", (source,)).fetchone()[0]
    return conn.execute("SELECT count(*) FROM poi").fetchone()[0]


# ---------------------------------------------------------------- POST /api/pois/fetch


def test_fetch_is_503_when_network_disabled(client):
    resp = client.post("/api/pois/fetch", json={"bbox": KEY_LARGO})
    assert resp.status_code == 503
    assert resp.get_json() == {"error": "network disabled"}


def test_fetch_all_sources_by_default_and_upserts(client, online, conn):
    resp = client.post("/api/pois/fetch", json={"bbox": KEY_LARGO})

    assert resp.status_code == 200
    # osm: 6 kept elements; noaa: 3 approach wrecks + 1 approach obstruction + the
    # coastal Spiegel Grove (2 cells merged to one); wikidata: 3 items.
    assert resp.get_json() == {"fetched": {"osm": 6, "noaa": 5, "wikidata": 3}}
    assert (count(conn, "osm"), count(conn, "noaa"), count(conn, "wikidata")) == (6, 5, 3)
    hosts = {urlsplit(u).netloc for _, u, _ in online.calls}
    assert hosts == {"overpass-api.de", "encdirect.noaa.gov", "query.wikidata.org"}

    # The fetched rows are what GET serves.
    feats = client.get("/api/pois?q=spiegel").get_json()["features"]
    assert {f["properties"]["source"] for f in feats} == {"osm", "wikidata"}


def test_fetch_selected_sources_only(client, online, conn):
    resp = client.post("/api/pois/fetch", json={"bbox": KEY_LARGO, "sources": ["wikidata"]})

    assert resp.get_json() == {"fetched": {"wikidata": 3}}
    assert {urlsplit(u).netloc for _, u, _ in online.calls} == {"query.wikidata.org"}
    assert count(conn) == 3


def test_refetch_updates_changed_fields_without_duplicates(client, online, conn, tmp_path):
    client.post("/api/pois/fetch", json={"bbox": KEY_LARGO, "sources": ["osm"]})
    conn.execute("UPDATE poi SET fetched_at = '2000-01-01T00:00:00Z'")
    conn.commit()

    changed = load("overpass_keylargo.json")
    changed["elements"][1]["tags"]["name"] = "Molasses Reef (south)"
    changed["elements"][1]["tags"]["scuba_diving:maxdepth"] = "15 m"
    changed["elements"][1]["lat"] = 25.1200
    (tmp_path / "changed.json").write_text(json.dumps(changed))
    online.overpass = tmp_path / "changed.json"

    resp = client.post("/api/pois/fetch", json={"bbox": KEY_LARGO, "sources": ["osm"]})

    assert resp.get_json() == {"fetched": {"osm": 6}}
    assert count(conn) == 6
    row = conn.execute(
        "SELECT name, depth_m, lat, fetched_at FROM poi WHERE source_ref = 'node/1000000002'"
    ).fetchone()
    assert tuple(row)[:3] == ("Molasses Reef (south)", 15.0, 25.12)
    assert row[3] > "2000-01-01T00:00:00Z"


def test_one_failing_source_does_not_fail_the_others(client, online, conn):
    online.fail = {"encdirect.noaa.gov"}

    resp = client.post("/api/pois/fetch", json={"bbox": KEY_LARGO})

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["fetched"] == {"osm": 6, "wikidata": 3}
    assert set(body["errors"]) == {"noaa"}
    assert "cannot reach encdirect.noaa.gov" in body["errors"]["noaa"]
    assert count(conn) == 9


def test_all_sources_failing_is_502(client, online):
    online.fail = {"encdirect.noaa.gov", "overpass-api.de", "query.wikidata.org"}

    resp = client.post("/api/pois/fetch", json={"bbox": KEY_LARGO})

    assert resp.status_code == 502
    body = resp.get_json()
    assert body["fetched"] == {}
    assert set(body["errors"]) == {"osm", "noaa", "wikidata"}
    assert "error" in body


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"bbox": "-80.45,24.95,-80.25,25.15"},  # contract: a list
        {"bbox": [-80.45, 24.95, -80.25]},
        {"bbox": [-80.25, 24.95, -80.45, 25.15]},  # west > east
        {"bbox": KEY_LARGO, "sources": ["osm", "marinetraffic"]},
        {"bbox": KEY_LARGO, "sources": "osm"},
    ],
)
def test_fetch_bad_request_is_400(client, online, body):
    resp = client.post("/api/pois/fetch", json=body)
    assert resp.status_code == 400
    assert "error" in resp.get_json()
    assert online.calls == []


def test_overpass_rejects_bbox_over_4_degrees(client, online):
    resp = client.post("/api/pois/fetch", json={"bbox": [-82.0, 24.0, -77.0, 26.0]})
    assert resp.status_code == 400
    assert "Overpass" in resp.get_json()["error"]
    assert online.calls == []


def test_large_bbox_allowed_without_osm(client, online):
    resp = client.post(
        "/api/pois/fetch", json={"bbox": [-82.0, 24.0, -77.0, 26.0], "sources": ["wikidata"]}
    )
    assert resp.status_code == 200


# ---------------------------------------------------------------- TheDiveAPI (needs RAPIDAPI_KEY)


def test_thediveapi_joins_the_default_sources_only_with_a_key(app, client, online, conn):
    resp = client.post("/api/pois/fetch", json={"bbox": KEY_LARGO})
    assert set(resp.get_json()["fetched"]) == {"osm", "noaa", "wikidata"}

    app.config["RAPIDAPI_KEY"] = "test-key-not-real"
    resp = client.post("/api/pois/fetch", json={"bbox": KEY_LARGO})

    assert resp.status_code == 200
    assert resp.get_json()["fetched"]["thediveapi"] == 4
    assert resp.get_json()["fetched"]["divecentres"] == 3  # the same key; Sunset House once
    assert count(conn, "thediveapi") == 4
    shops = client.get("/api/pois?q=foster").get_json()["features"]
    assert [(f["properties"]["kind"], f["properties"]["source"]) for f in shops] == [
        ("dive_shop", "divecentres")
    ]
    feats = client.get("/api/pois?q=holiday").get_json()["features"]
    assert [f["properties"]["name"] for f in feats] == ["Holiday Inn Drop-Off"]
    assert feats[0]["properties"]["source"] == "thediveapi"


def test_fetch_passes_on_what_a_source_noted(app, client, online):
    app.config["RAPIDAPI_KEY"] = "test-key-not-real"
    body = client.post(
        "/api/pois/fetch", json={"bbox": KEY_LARGO, "sources": ["thediveapi"]}
    ).get_json()
    assert body == {
        "fetched": {"thediveapi": 4},
        "notes": {"thediveapi": {"remaining": 19, "limit": 20, "capped": False, "period": None}},
    }


@pytest.mark.parametrize("source", ["thediveapi", "divecentres"])
def test_rapidapi_sources_asked_for_without_a_key_are_400(client, online, source):
    resp = client.post("/api/pois/fetch", json={"bbox": KEY_LARGO, "sources": [source]})
    assert resp.status_code == 400
    assert "RAPIDAPI_KEY" in resp.get_json()["error"]
    assert online.calls == []


def test_rapidapi_key_comes_from_the_environment(monkeypatch, tmp_path):
    from thermocline import create_app

    monkeypatch.setenv("RAPIDAPI_KEY", "from-env")
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3")})
    assert app.config["RAPIDAPI_KEY"] == "from-env"


# ---------------------------------------------------------------- flask fetch-pois


def test_cli_fetches_and_prints_counts(runner, online, conn):
    result = runner.invoke(
        args=[
            "fetch-pois",
            "--bbox",
            "-80.45,24.95,-80.25,25.15",
            "--source",
            "osm",
            "--source",
            "wikidata",
        ]
    )

    assert result.exit_code == 0, result.output
    assert "osm: 6" in result.output
    assert "wikidata: 3" in result.output
    assert "noaa" not in result.output
    assert count(conn) == 9


def test_cli_reports_a_failing_source_and_keeps_going(runner, online, conn):
    online.fail = {"overpass-api.de"}

    result = runner.invoke(args=["fetch-pois", "--bbox", "-80.45,24.95,-80.25,25.15"])

    assert result.exit_code == 0, result.output
    assert "osm: error:" in result.output
    assert "noaa: 5" in result.output
    assert count(conn) == 8


def test_cli_exits_nonzero_when_network_disabled(runner):
    result = runner.invoke(args=["fetch-pois", "--bbox", "-80.45,24.95,-80.25,25.15"])
    assert result.exit_code != 0
    assert "network disabled" in result.output


def test_cli_bad_bbox_is_a_usage_error(runner, online):
    result = runner.invoke(args=["fetch-pois", "--bbox", "1,2,3"])
    assert result.exit_code == 2
    assert online.calls == []
