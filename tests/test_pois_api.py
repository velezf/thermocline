"""GET /api/pois: reads the local poi table only (docs/api.md, Points of interest)."""

import pytest


@pytest.fixture
def make_poi(conn):
    counter = {"n": 0}

    def _make(kind="wreck", name="Test Wreck", lat=25.0, lon=-80.3, **kw):
        counter["n"] += 1
        cols = {
            "kind": kind,
            "name": name,
            "lat": lat,
            "lon": lon,
            "source": "osm",
            "source_ref": f"node/{counter['n']}",
            **kw,
        }
        cur = conn.execute(
            f"INSERT INTO poi ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            tuple(cols.values()),
        )
        conn.commit()
        return cur.lastrowid

    return _make


def names(resp):
    return [f["properties"]["name"] for f in resp.get_json()["features"]]


def test_bbox_returns_geojson_feature_collection(client, make_poi):
    pid = make_poi(
        kind="wreck",
        name="Spiegel Grove",
        lat=25.066,
        lon=-80.312,
        depth_m=40.0,
        description="Landing ship dock",
        url="https://www.openstreetmap.org/node/1",
    )
    make_poi(name="Far away", lat=10.0, lon=10.0)

    resp = client.get("/api/pois?bbox=-80.5,24.9,-80.2,25.2")

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["type"] == "FeatureCollection"
    assert len(body["features"]) == 1
    feat = body["features"][0]
    assert feat["type"] == "Feature"
    assert feat["geometry"] == {"type": "Point", "coordinates": [-80.312, 25.066]}
    assert feat["properties"] == {
        "id": pid,
        "kind": "wreck",
        "name": "Spiegel Grove",
        "depth_m": 40.0,
        "description": "Landing ship dock",
        "url": "https://www.openstreetmap.org/node/1",
        "source": "osm",
    }


def test_kinds_filter(client, make_poi):
    make_poi(kind="wreck", name="A wreck")
    make_poi(kind="dive_shop", name="A shop")
    make_poi(kind="divespot", name="A spot")

    resp = client.get("/api/pois?bbox=-81,24,-80,26&kinds=wreck,divespot")

    assert sorted(names(resp)) == ["A spot", "A wreck"]


def test_unknown_kind_is_400(client):
    resp = client.get("/api/pois?bbox=-81,24,-80,26&kinds=wreck,submarine")
    assert resp.status_code == 400
    assert "error" in resp.get_json()


@pytest.mark.parametrize(
    "query",
    [
        "",  # neither bbox nor q
        "bbox=1,2,3",
        "bbox=a,b,c,d",
        "bbox=-80,26,-81,24&kinds=wreck",  # s > n
        "bbox=-200,0,0,10",
    ],
)
def test_bad_or_missing_bbox_is_400(client, query):
    resp = client.get(f"/api/pois?{query}")
    assert resp.status_code == 400
    assert "error" in resp.get_json()


def test_bbox_crossing_antimeridian(client, make_poi):
    make_poi(name="East of 180", lat=-17.0, lon=179.5)
    make_poi(name="West of 180", lat=-17.0, lon=-179.5)
    make_poi(name="Greenwich", lat=-17.0, lon=0.0)

    resp = client.get("/api/pois?bbox=179,-18,-179,-16")

    assert sorted(names(resp)) == ["East of 180", "West of 180"]


def test_cap_2000_prefers_named_features(client, conn):
    rows = [("divespot", None, 25.0, -80.3, "osm", f"node/u{i}") for i in range(2000)]
    rows += [("wreck", f"Named {i}", 25.0, -80.3, "osm", f"node/n{i}") for i in range(5)]
    conn.executemany(
        "INSERT INTO poi (kind, name, lat, lon, source, source_ref) VALUES (?,?,?,?,?,?)", rows
    )
    conn.commit()

    feats = client.get("/api/pois?bbox=-81,24,-80,26").get_json()["features"]

    assert len(feats) == 2000
    assert {f["properties"]["name"] for f in feats[:5]} == {f"Named {i}" for i in range(5)}


def test_q_searches_names_case_insensitively_without_bbox(client, make_poi):
    make_poi(name="Spiegel Grove", lat=25.0, lon=-80.3)
    make_poi(name="Duane", lat=24.98, lon=-80.38)
    make_poi(name="USS Spiegel replica", lat=-30.0, lon=150.0)
    make_poi(name=None)

    resp = client.get("/api/pois?q=spiegel")

    assert resp.status_code == 200
    # Names starting with the query rank first.
    assert names(resp) == ["Spiegel Grove", "USS Spiegel replica"]


def test_q_combines_with_bbox_and_kinds(client, make_poi):
    make_poi(kind="wreck", name="Grove wreck", lat=25.0, lon=-80.3)
    make_poi(kind="dive_shop", name="Grove Dive Shop", lat=25.0, lon=-80.3)
    make_poi(kind="wreck", name="Grove far", lat=40.0, lon=-70.0)

    resp = client.get("/api/pois?q=grove&bbox=-81,24,-80,26&kinds=wreck")

    assert names(resp) == ["Grove wreck"]


def test_q_caps_at_20(client, conn):
    rows = [("wreck", f"Wreck {i:02d}", 25.0, -80.3, "noaa", f"w{i}") for i in range(30)]
    conn.executemany(
        "INSERT INTO poi (kind, name, lat, lon, source, source_ref) VALUES (?,?,?,?,?,?)", rows
    )
    conn.commit()

    assert len(names(client.get("/api/pois?q=wreck"))) == 20


def test_q_treats_like_wildcards_literally(client, make_poi):
    make_poi(name="100% Reef")
    make_poi(name="1000 Reef")

    assert names(client.get("/api/pois?q=100%25")) == ["100% Reef"]


def test_get_never_touches_network(app, client, make_poi):
    class Boom:
        def __getattr__(self, name):
            raise AssertionError("GET /api/pois must not use the network")

    app.config["POIS_SESSION"] = Boom()
    app.config["NETWORK_ENABLED"] = True
    make_poi()
    assert client.get("/api/pois?bbox=-81,24,-80,26").status_code == 200
