import json
import threading
from pathlib import Path

import pytest

from thermocline.ais.store import VesselStore

FIXTURES = Path(__file__).parent / "fixtures" / "ais"
T0 = 1_796_000_000.0  # 2026-11-30T00:53:20Z


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def load(name):
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(clock):
    return VesselStore(clock=clock)


def test_position_report_becomes_geojson_feature(store):
    feature = store.ingest(load("position_report.json"))
    assert feature["type"] == "Feature"
    assert feature["geometry"] == {"type": "Point", "coordinates": [-80.1918, 25.7617]}
    assert feature["properties"] == {
        "mmsi": 368207620,
        "name": "EXAMPLE VESSEL",
        "sog_kn": 12.4,
        "cog_deg": 86.7,
        "heading_deg": 87,
        "ship_type": None,
        "updated": "2026-11-30T00:53:20Z",
    }
    assert store.query() == [feature]
    assert store.count() == 1


def test_static_data_merges_into_positioned_vessel(store):
    store.ingest(load("class_b_position.json"))
    store.ingest(load("static_data_report_a.json"))
    feature = store.ingest(load("static_data_report_b.json"))
    props = feature["properties"]
    assert props["name"] == "DIVE BOAT ONE"
    assert props["ship_type"] == 37
    assert props["heading_deg"] is None
    assert feature["geometry"]["coordinates"] == [-80.3802, 25.0101]


def test_static_only_vessel_is_not_listed_until_it_reports_a_position(store):
    assert store.ingest(load("ship_static_data.json")) is None
    assert store.query() == []
    assert store.count() == 0
    feature = store.ingest(load("position_report_doc_example.json"))
    assert feature["properties"]["ship_type"] == 70


def test_ignored_message_returns_none(store):
    assert store.ingest(load("subscription_confirmation.json")) is None
    assert store.count() == 0


def test_vessels_expire_after_30_minutes_without_update(store, clock):
    store.ingest(load("position_report.json"))
    clock.t += 29 * 60
    store.ingest(load("class_b_position.json"))
    assert store.count() == 2
    clock.t += 60 + 1  # first vessel now 30 min 1 s old
    assert [f["properties"]["mmsi"] for f in store.query()] == [367555010]
    clock.t += 30 * 60
    assert store.query() == []
    assert store.count() == 0


def test_update_refreshes_expiry(store, clock):
    store.ingest(load("position_report.json"))
    clock.t += 25 * 60
    store.ingest(load("position_report.json"))
    clock.t += 25 * 60
    assert store.count() == 1


def test_bbox_query(store):
    store.ingest(load("position_report.json"))  # Miami, -80.19 25.76
    store.ingest(load("class_b_position.json"))  # Keys, -80.38 25.01
    miami = store.query((-80.3, 25.5, -80.0, 26.0))
    assert [f["properties"]["mmsi"] for f in miami] == [368207620]
    both = store.query((-81, 24, -80, 26))
    assert len(both) == 2
    assert store.query((10, 10, 20, 20)) == []


def test_bbox_query_across_antimeridian(store):
    msg = load("position_report.json")
    msg["Message"]["PositionReport"].update(Latitude=-17.7, Longitude=179.5)
    store.ingest(msg)
    assert len(store.query((178.0, -19.0, -178.0, -16.0))) == 1
    assert store.query((-178.0, -19.0, 178.0, -16.0)) == []


def test_feature_collection(store):
    store.ingest(load("position_report.json"))
    fc = store.feature_collection()
    assert fc["type"] == "FeatureCollection"
    assert len(fc["features"]) == 1


def test_subscribers_all_receive_updates(store):
    a = store.subscribe()
    b = store.subscribe()
    feature = store.ingest(load("position_report.json"))
    assert a.get(timeout=0) == feature
    assert b.get(timeout=0) == feature
    assert a.get(timeout=0) is None


def test_static_only_update_is_not_published(store):
    sub = store.subscribe()
    store.ingest(load("ship_static_data.json"))
    assert sub.get(timeout=0) is None


def test_unsubscribed_client_receives_nothing(store):
    sub = store.subscribe()
    store.unsubscribe(sub)
    store.unsubscribe(sub)  # idempotent
    store.ingest(load("position_report.json"))
    assert sub.get(timeout=0) is None
    assert store.subscriber_count() == 0


def test_subscriber_overflow_drops_oldest(clock):
    store = VesselStore(clock=clock, queue_size=2)
    sub = store.subscribe()
    for lon in (-80.1, -80.2, -80.3):
        msg = load("position_report.json")
        msg["Message"]["PositionReport"]["Longitude"] = lon
        store.ingest(msg)
    got = [sub.get(timeout=0)["geometry"]["coordinates"][0] for _ in range(2)]
    assert got == [-80.2, -80.3]
    assert sub.dropped == 1
    assert sub.get(timeout=0) is None


def test_get_blocks_until_published(store):
    sub = store.subscribe()
    result = {}

    def reader():
        result["item"] = sub.get(timeout=5)

    t = threading.Thread(target=reader)
    t.start()
    store.ingest(load("position_report.json"))
    t.join(5)
    assert result["item"]["properties"]["mmsi"] == 368207620
