import json
import math
from pathlib import Path

import pytest
from conftest import signed_in

from thermocline import create_app

FIXTURES = Path(__file__).parent / "fixtures" / "ais"
DISABLED = {"error": "AIS disabled: set AISSTREAM_API_KEY"}


def load(name):
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def keyed_app(tmp_path):
    return signed_in(
        create_app(
            {
                "TESTING": True,
                "DATABASE": str(tmp_path / "test.sqlite3"),
                "NETWORK_ENABLED": True,
                "AISSTREAM_API_KEY": "secret-test-key",
            }
        )
    )


@pytest.fixture
def keyed(keyed_app):
    return keyed_app.test_client()


@pytest.fixture
def service(keyed_app):
    return keyed_app.extensions["ais"]


class FakeRelay:
    def __init__(self, api_key, store):
        self.api_key = api_key
        self.store = store
        self.bboxes = []
        self.starts = 0
        self.connected = False
        self.last_message_at = None
        self.last_error = None
        self.retry_at = None

    def set_bbox(self, bbox):
        self.bboxes.append(tuple(bbox))

    def start(self):
        self.starts += 1

    def stop(self, timeout=5.0):
        pass


# -- without a key -------------------------------------------------------------


def test_status_without_key(client):
    assert client.get("/api/ais/status").get_json() == {
        "enabled": False,
        "connected": False,
        "vessels": 0,
        "bbox": None,
        "state": "off",
        "last_message_s": None,
        "error": None,
        "retry_in_s": None,
    }


def test_watch_without_key_is_409(client):
    resp = client.post("/api/ais/watch", json={"bbox": [-80.5, 24.5, -80.0, 25.0]})
    assert resp.status_code == 409
    assert resp.get_json() == DISABLED


def test_vessels_without_key_is_empty(client):
    assert client.get("/api/ais/vessels").get_json() == {
        "type": "FeatureCollection",
        "features": [],
    }


def test_stream_without_key_is_409(client):
    resp = client.get("/api/ais/stream")
    assert resp.status_code == 409
    assert resp.get_json() == DISABLED


# -- watch ---------------------------------------------------------------------


def test_watch_sets_the_area_and_returns_status(keyed, service):
    resp = keyed.post("/api/ais/watch", json={"bbox": [-80.5, 24.5, -80.0, 25.0]})
    assert resp.status_code == 200
    assert resp.get_json() == {
        "enabled": True,
        "connected": False,
        "vessels": 0,
        "bbox": [-80.5, 24.5, -80.0, 25.0],
        "state": "idle",  # the relay has not started (never under app.testing)
        "last_message_s": None,
        "error": None,
        "retry_in_s": None,
    }
    assert keyed.get("/api/ais/status").get_json()["bbox"] == [-80.5, 24.5, -80.0, 25.0]
    assert service.relay is None  # never started under app.testing


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"bbox": "x"},
        {"bbox": [1, 2, 3]},
        {"bbox": [1, 2, 3, "4"]},
        {"bbox": [True, 0, 1, 1]},
        {"bbox": [-80, 26, -79, 25]},  # south above north
        {"bbox": [-80, 25, -80, 26]},  # zero width
        {"bbox": [-80, 25, -79, 95]},  # latitude out of range
        {"bbox": [-190, 25, -79, 26]},  # longitude out of range
        {"bbox": [float("nan"), 25, -79, 26]},
    ],
)
def test_watch_rejects_bad_bbox(keyed, body):
    if body is None:
        resp = keyed.post("/api/ais/watch", data="nope", content_type="application/json")
    else:
        resp = keyed.post("/api/ais/watch", json=body)
    assert resp.status_code == 400
    assert "bbox" in resp.get_json()["error"]


def test_watch_clamps_a_huge_area_around_its_centre(keyed_app, keyed):
    keyed_app.config["AIS_MAX_AREA_DEG2"] = 25.0
    resp = keyed.post("/api/ais/watch", json={"bbox": [-100, 0, -60, 40]})
    w, s, e, n = resp.get_json()["bbox"]
    assert (e - w) * (n - s) == pytest.approx(25.0, rel=1e-3)
    assert ((w + e) / 2, (s + n) / 2) == pytest.approx((-80, 20))
    assert (e - w) / (n - s) == pytest.approx(1.0)  # aspect ratio kept


def test_watch_clamp_across_antimeridian(keyed_app, keyed):
    keyed_app.config["AIS_MAX_AREA_DEG2"] = 4.0
    resp = keyed.post("/api/ais/watch", json={"bbox": [170, -20, -170, -15]})  # 20 x 5 deg
    w, s, e, n = resp.get_json()["bbox"]
    assert w > e  # still crosses the antimeridian
    width = e + 360 - w
    assert width * (n - s) == pytest.approx(4.0, rel=1e-3)
    assert w == pytest.approx(180 - 2.0)
    assert e == pytest.approx(-180 + 2.0)


def test_watch_needs_network(keyed_app, keyed):
    keyed_app.config["NETWORK_ENABLED"] = False
    resp = keyed.post("/api/ais/watch", json={"bbox": [-80.5, 24.5, -80.0, 25.0]})
    assert resp.status_code == 503
    assert resp.get_json() == {"error": "network disabled"}


def test_relay_starts_lazily_on_first_watch(keyed_app, keyed, service):
    keyed_app.testing = False
    made = []
    service.relay_factory = lambda key, store: made.append(FakeRelay(key, store)) or made[-1]
    keyed.get("/api/ais/status")
    assert made == []
    keyed.post("/api/ais/watch", json={"bbox": [-80.5, 24.5, -80.0, 25.0]})
    keyed.post("/api/ais/watch", json={"bbox": [-80.3, 25.5, -80.0, 26.0]})
    assert len(made) == 1
    relay = made[0]
    assert relay.api_key == "secret-test-key"
    assert relay.store is service.store
    assert relay.bboxes == [(-80.5, 24.5, -80.0, 25.0), (-80.3, 25.5, -80.0, 26.0)]
    assert relay.starts >= 1
    relay.connected = True
    assert keyed.get("/api/ais/status").get_json()["connected"] is True


def test_api_key_never_reaches_the_browser(keyed, service):
    service.store.ingest(load("position_report.json"))
    bodies = [
        keyed.post("/api/ais/watch", json={"bbox": [-81, 24, -80, 26]}).get_data(as_text=True),
        keyed.get("/api/ais/status").get_data(as_text=True),
        keyed.get("/api/ais/vessels").get_data(as_text=True),
    ]
    assert not any("secret-test-key" in b for b in bodies)


# -- vessels -------------------------------------------------------------------


def test_vessels_geojson_and_status_count(keyed, service):
    service.store.ingest(load("position_report.json"))
    service.store.ingest(load("class_b_position.json"))
    fc = keyed.get("/api/ais/vessels").get_json()
    assert fc["type"] == "FeatureCollection"
    assert {f["properties"]["mmsi"] for f in fc["features"]} == {368207620, 367555010}
    props = fc["features"][0]["properties"]
    assert set(props) == {
        "mmsi",
        "name",
        "sog_kn",
        "cog_deg",
        "heading_deg",
        "ship_type",
        "updated",
    }
    assert keyed.get("/api/ais/status").get_json()["vessels"] == 2


def test_vessels_bbox_filter(keyed, service):
    service.store.ingest(load("position_report.json"))
    service.store.ingest(load("class_b_position.json"))
    fc = keyed.get("/api/ais/vessels?bbox=-80.3,25.5,-80.0,26.0").get_json()
    assert [f["properties"]["mmsi"] for f in fc["features"]] == [368207620]


@pytest.mark.parametrize("bbox", ["1,2,3", "a,b,c,d", "-80,26,-79,25"])
def test_vessels_bad_bbox_is_400(keyed, bbox):
    assert keyed.get(f"/api/ais/vessels?bbox={bbox}").status_code == 400


# -- stream --------------------------------------------------------------------


def events(resp):
    """Yield parsed SSE blocks (dicts of field -> value, comments under ':')."""
    buf = ""
    for chunk in resp.response:
        buf += chunk.decode() if isinstance(chunk, bytes) else chunk
        while "\n\n" in buf:
            block, buf = buf.split("\n\n", 1)
            fields = {}
            for line in block.split("\n"):
                key, _, value = line.partition(":")
                fields[key or ":"] = value.removeprefix(" ")
            yield fields


def test_stream_sends_vessel_events(keyed, service):
    resp = keyed.get("/api/ais/stream", buffered=False)
    assert resp.status_code == 200
    assert resp.mimetype == "text/event-stream"
    assert resp.headers["Cache-Control"] == "no-cache"
    assert service.store.subscriber_count() == 1
    feature = service.store.ingest(load("position_report.json"))
    first = next(e for e in events(resp) if "event" in e)
    assert first["event"] == "vessel"
    assert json.loads(first["data"]) == feature
    resp.close()
    assert service.store.subscriber_count() == 0


def test_stream_starts_with_known_vessels(keyed, service):
    feature = service.store.ingest(load("class_b_position.json"))
    resp = keyed.get("/api/ais/stream", buffered=False)
    first = next(e for e in events(resp) if "event" in e)
    assert json.loads(first["data"]) == feature
    resp.close()


def test_stream_heartbeat_comment(keyed_app, keyed, service):
    keyed_app.config["AIS_SSE_HEARTBEAT_S"] = 0.01
    resp = keyed.get("/api/ais/stream", buffered=False)
    first = next(e for e in events(resp) if ":" in e)
    assert first[":"] == "heartbeat"
    resp.close()
    assert service.store.subscriber_count() == 0


def test_clamped_area_is_finite(keyed):
    resp = keyed.post("/api/ais/watch", json={"bbox": [-180, -90, 180, 90]})
    assert resp.status_code == 200
    assert all(math.isfinite(v) for v in resp.get_json()["bbox"])


# -- one state for "is ship tracking working" ------------------------------------------


@pytest.mark.parametrize(
    "enabled, started, connected, age, retrying, state",
    [
        (False, False, False, None, False, "off"),
        (True, False, False, None, False, "idle"),
        (True, True, False, None, False, "connecting"),
        (True, True, False, None, True, "retrying"),
        (True, True, True, None, False, "waiting"),
        (True, True, True, 30, False, "live"),
        (True, True, True, 121, False, "waiting"),  # nothing for over LIVE_WINDOW_S
    ],
)
def test_ship_state(enabled, started, connected, age, retrying, state):
    from thermocline.ais.service import ship_state

    got = ship_state(
        enabled=enabled, started=started, connected=connected, age=age, retrying=retrying
    )
    assert got == state


def test_status_reports_live_with_the_age_of_the_last_message(keyed, service):
    import time

    relay = FakeRelay("k", service.store)
    relay.connected = True
    relay.last_message_at = time.time() - 30
    service.relay = relay
    body = keyed.get("/api/ais/status").get_json()
    assert body["state"] == "live" and 29 <= body["last_message_s"] <= 31
    assert body["error"] is None and body["retry_in_s"] is None


def test_status_reports_retrying_with_the_error_and_the_wait(keyed, service):
    import time

    relay = FakeRelay("k", service.store)
    relay.last_error = "TimeoutError: timed out during opening handshake"
    relay.retry_at = time.time() + 20
    service.relay = relay
    body = keyed.get("/api/ais/status").get_json()
    assert body["state"] == "retrying"
    assert body["error"] == "TimeoutError: timed out during opening handshake"
    assert 19 <= body["retry_in_s"] <= 21


def test_status_stays_retrying_through_the_next_attempt_after_a_failure(keyed, service):
    # Seen live: a handshake times out after ~10 s and the pause between tries is short, so
    # most polls land mid-attempt. Until a connection works, the last failure still shows.
    relay = FakeRelay("k", service.store)
    relay.last_error = "TimeoutError: timed out during opening handshake"
    relay.retry_at = None  # trying again right now
    service.relay = relay
    body = keyed.get("/api/ais/status").get_json()
    assert body["state"] == "retrying"
    assert body["error"] == "TimeoutError: timed out during opening handshake"
    assert body["retry_in_s"] is None
