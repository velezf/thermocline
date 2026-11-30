import json
from pathlib import Path

import pytest

from thermocline.ais.messages import parse_message

FIXTURES = Path(__file__).parent / "fixtures" / "ais"


def load(name):
    return json.loads((FIXTURES / name).read_text())


def test_position_report():
    update = parse_message(load("position_report.json"))
    assert update.mmsi == 368207620
    assert update.fields == {
        "lat": 25.7617,
        "lon": -80.1918,
        "sog_kn": 12.4,
        "cog_deg": 86.7,
        "heading_deg": 87,
        "name": "EXAMPLE VESSEL",
    }


def test_documentation_example_falls_back_to_metadata_position():
    update = parse_message(load("position_report_doc_example.json"))
    assert update.mmsi == 368207620
    assert update.fields["lat"] == 25.7617
    assert update.fields["lon"] == -80.1918
    assert update.fields["heading_deg"] == 87


def test_accepts_raw_bytes_and_text():
    raw = (FIXTURES / "position_report.json").read_bytes()
    assert parse_message(raw).mmsi == 368207620
    assert parse_message(raw.decode()).mmsi == 368207620


def test_class_b_unavailable_values_become_none():
    update = parse_message(load("class_b_position.json"))
    assert update.mmsi == 367555010
    assert update.fields["sog_kn"] == 0.1
    assert update.fields["heading_deg"] is None  # 511 = not available
    assert update.fields["cog_deg"] is None  # 360 = not available
    assert "name" not in update.fields  # empty ShipName never wipes a known name


def test_extended_class_b_carries_name_and_type():
    update = parse_message(load("extended_class_b.json"))
    assert update.fields["name"] == "REEF RUNNER"
    assert update.fields["ship_type"] == 37
    assert update.fields["lat"] == 24.955


def test_ship_static_data_trims_name_and_maps_type():
    update = parse_message(load("ship_static_data.json"))
    assert update.mmsi == 368207620
    assert update.fields == {"name": "EXAMPLE VESSEL", "ship_type": 70}


def test_static_data_report_parts():
    a = parse_message(load("static_data_report_a.json"))
    b = parse_message(load("static_data_report_b.json"))
    assert a.fields == {"name": "DIVE BOAT ONE"}
    assert b.fields == {"name": "DIVE BOAT ONE", "ship_type": 37}


@pytest.mark.parametrize(
    "name", ["subscription_confirmation.json", "base_station_report.json"]
)
def test_ignored_message_types(name):
    assert parse_message(load(name)) is None


def test_unavailable_position_is_ignored():
    msg = load("position_report.json")
    msg["Message"]["PositionReport"].update(Latitude=91, Longitude=181)
    msg["MetaData"].update(latitude=91, longitude=181)
    assert parse_message(msg) is None


def test_invalid_report_is_ignored():
    msg = load("position_report.json")
    msg["Message"]["PositionReport"]["Valid"] = False
    assert parse_message(msg) is None


@pytest.mark.parametrize("raw", [b"not json", "[]", {"error": "Api Key Is Not Valid"}, {}])
def test_garbage_and_errors_are_ignored(raw):
    assert parse_message(raw) is None
