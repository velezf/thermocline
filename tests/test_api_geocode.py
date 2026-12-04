"""GET /api/geocode and GET /api/reverse (Nominatim, server-side), offline on fixtures.

Fixtures in tests/fixtures/api/ are handwritten in Nominatim's documented format=jsonv2
shape (lat/lon strings, boundingbox [min_lat, max_lat, min_lon, max_lon], address object).
"""

import json
from pathlib import Path

import pytest
import requests

from thermocline.api.nominatim import EXTENSION_KEY, Nominatim, NominatimError

FIXTURES = Path(__file__).parent / "fixtures" / "api"
USER_AGENT = "thermocline/0.1 (personal dive log)"


def load(name):
    return json.loads((FIXTURES / name).read_text())


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")


class FakeSession:
    """Stands in for requests.Session: returns queued responses and records each call."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(
            {
                "url": url,
                "params": dict(params or {}),
                "headers": dict(headers or {}),
                "timeout": timeout,
            }
        )
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def online(app):
    """The app with network enabled and a fake-session Nominatim client installed."""
    app.config["NETWORK_ENABLED"] = True

    def _install(*responses):
        session = FakeSession(*responses)
        clock = FakeClock()
        app.extensions[EXTENSION_KEY] = Nominatim(session, clock=clock, sleep=clock.sleep)
        return session

    return _install


# --- GET /api/geocode ------------------------------------------------------------------


def test_geocode_maps_results(client, online):
    session = online(FakeResponse(load("nominatim_search_key_largo.json")))
    r = client.get("/api/geocode?q=Key Largo")
    assert r.status_code == 200
    body = r.get_json()
    assert body[0] == {
        "name": "Key Largo, Monroe County, Florida, United States",
        "lat": 25.0865048,
        "lon": -80.4472783,
        "bbox": [-80.4872783, 25.0465048, -80.4072783, 25.1265048],  # w, s, e, n
    }
    assert body[1]["name"].startswith("John Pennekamp")
    assert len(body) == 2

    (call,) = session.calls
    assert call["url"] == "https://nominatim.openstreetmap.org/search"
    assert call["params"]["q"] == "Key Largo"
    assert call["params"]["format"] == "jsonv2"
    assert call["headers"]["User-Agent"] == USER_AGENT
    assert call["timeout"]


def test_geocode_no_results(client, online):
    online(FakeResponse([]))
    assert client.get("/api/geocode?q=zzzzqqq").get_json() == []


def test_geocode_caches_repeated_queries(client, online):
    session = online(FakeResponse(load("nominatim_search_key_largo.json")))
    first = client.get("/api/geocode?q=Key Largo").get_json()
    second = client.get("/api/geocode?q=  key largo ").get_json()
    assert first == second
    assert len(session.calls) == 1


@pytest.mark.parametrize("qs", ["", "q=", "q=%20%20", "q=" + "x" * 300])
def test_geocode_bad_query(client, online, qs):
    session = online()
    r = client.get(f"/api/geocode?{qs}")
    assert r.status_code == 400
    assert "error" in r.get_json()
    assert session.calls == []


def test_geocode_network_disabled(client, app):
    session = FakeSession()
    app.extensions[EXTENSION_KEY] = Nominatim(session)
    r = client.get("/api/geocode?q=Bonaire")
    assert r.status_code == 503
    assert r.get_json() == {"error": "network disabled"}
    assert session.calls == []


@pytest.mark.parametrize(
    "failure",
    [
        FakeResponse({"error": "busy"}, status_code=503),
        FakeResponse(ValueError("not json")),
        FakeResponse({"unexpected": "shape"}),
        requests.ConnectionError("down"),
    ],
)
def test_geocode_upstream_failure_is_502(client, online, failure):
    online(failure)
    r = client.get("/api/geocode?q=Cozumel")
    assert r.status_code == 502
    assert "error" in r.get_json()


def test_geocode_failure_is_not_cached(client, online):
    session = online(
        requests.ConnectionError("down"), FakeResponse(load("nominatim_search_key_largo.json"))
    )
    assert client.get("/api/geocode?q=Key Largo").status_code == 502
    assert client.get("/api/geocode?q=Key Largo").status_code == 200
    assert len(session.calls) == 2


# --- GET /api/reverse ------------------------------------------------------------------


def test_reverse_short_label_prefers_town(client, online):
    session = online(FakeResponse(load("nominatim_reverse_town.json")))
    r = client.get("/api/reverse?lat=25.0867&lon=-80.447")
    assert r.status_code == 200
    assert r.get_json() == {"name": "Key Largo"}
    (call,) = session.calls
    assert call["url"] == "https://nominatim.openstreetmap.org/reverse"
    assert call["params"]["format"] == "jsonv2"
    assert float(call["params"]["lat"]) == 25.0867
    assert float(call["params"]["lon"]) == -80.447
    assert call["headers"]["User-Agent"] == USER_AGENT


def test_reverse_falls_back_to_county(client, online):
    online(FakeResponse(load("nominatim_reverse_county.json")))
    assert client.get("/api/reverse?lat=24.6&lon=-81.2").get_json() == {"name": "Monroe County"}


def test_reverse_open_ocean_is_null(client, online):
    online(FakeResponse(load("nominatim_reverse_ocean.json")))
    r = client.get("/api/reverse?lat=30&lon=-45")
    assert r.status_code == 200
    assert r.get_json() == {"name": None}


def test_reverse_caches(client, online):
    session = online(FakeResponse(load("nominatim_reverse_town.json")))
    client.get("/api/reverse?lat=25.0867&lon=-80.447")
    client.get("/api/reverse?lat=25.0867&lon=-80.447")
    assert len(session.calls) == 1


@pytest.mark.parametrize("qs", ["", "lat=1", "lat=a&lon=1", "lat=1&lon=200", "lat=-91&lon=0"])
def test_reverse_bad_params(client, online, qs):
    session = online()
    r = client.get(f"/api/reverse?{qs}")
    assert r.status_code == 400
    assert "error" in r.get_json()
    assert session.calls == []


def test_reverse_network_disabled(client, app):
    app.extensions[EXTENSION_KEY] = Nominatim(FakeSession())
    r = client.get("/api/reverse?lat=1&lon=1")
    assert r.status_code == 503
    assert r.get_json() == {"error": "network disabled"}


def test_reverse_upstream_failure_is_502(client, online):
    online(requests.Timeout("slow"))
    r = client.get("/api/reverse?lat=1&lon=1")
    assert r.status_code == 502
    assert "error" in r.get_json()


# --- client: throttle ------------------------------------------------------------------


def test_client_throttles_to_one_request_per_second():
    clock = FakeClock()
    session = FakeSession(FakeResponse([]), FakeResponse([]), FakeResponse([]))
    nom = Nominatim(session, clock=clock, sleep=clock.sleep)
    nom.search("a")
    assert clock.slept == []
    clock.now += 0.25
    nom.search("b")
    assert clock.slept == [pytest.approx(0.75)]
    clock.now += 5
    nom.search("c")
    assert len(clock.slept) == 1
    assert len(session.calls) == 3


def test_client_cache_hit_does_not_throttle():
    clock = FakeClock()
    nom = Nominatim(FakeSession(FakeResponse([])), clock=clock, sleep=clock.sleep)
    nom.search("a")
    nom.search("a")
    assert clock.slept == []


def test_client_cache_is_bounded():
    clock = FakeClock()
    session = FakeSession(*[FakeResponse([]) for _ in range(4)])
    nom = Nominatim(session, clock=clock, sleep=clock.sleep, cache_size=2)
    for q in ("a", "b", "c", "a"):  # "a" was evicted by "c"
        nom.search(q)
    assert len(session.calls) == 4


def test_client_raises_nominatim_error():
    nom = Nominatim(FakeSession(requests.ConnectionError("x")), sleep=lambda s: None)
    with pytest.raises(NominatimError):
        nom.search("a")


def test_default_session_is_created_lazily(app):
    """Without an injected client the app builds one around a real requests.Session."""
    from thermocline.api.nominatim import get_nominatim

    with app.app_context():
        nom = get_nominatim()
        assert isinstance(nom.session, requests.Session)
        assert get_nominatim() is nom
