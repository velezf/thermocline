"""Pure helpers behind the logbook sheet (thermocline.logbook.sheet)."""

import pytest

from thermocline.logbook import sheet


@pytest.mark.parametrize(
    "gas, label",
    [
        ({"o2": 0.21, "he": 0.0}, "Air"),
        ({"o2": 0.209}, "Air"),
        ({"o2": 0.32, "he": 0.0}, "EAN32"),
        ({"o2": 1.0, "he": 0.0}, "Oxygen"),
        ({"o2": 0.18, "he": 0.45}, "Trimix 18/45"),
        ({"o2": 0.10, "he": 0.90}, "Heliox 10/90"),
        ({"o2": 32}, "EAN32"),  # percent instead of fraction
    ],
)
def test_gas_label(gas, label):
    assert sheet.gas_label(gas) == label


def test_gas_labels_from_json_tolerates_garbage():
    assert sheet.gas_labels('[{"o2": 0.32}, {"o2": 1.0}]') == ["EAN32", "Oxygen"]
    assert sheet.gas_labels("[]") == []
    assert sheet.gas_labels("not json") == []
    assert sheet.gas_labels('{"o2": 0.32}') == []
    assert sheet.gas_labels('[{"he": 0.3}, 5]') == []


def test_surface_interval_same_day():
    prev = {"start_local": "2025-06-01T09:00:00", "duration_s": 3000}
    assert sheet.surface_interval_s(prev, "2025-06-01T11:00:00") == 7200 - 3000


def test_surface_interval_overnight_within_a_day():
    prev = {"start_local": "2025-06-01T20:00:00", "duration_s": 1800}
    assert sheet.surface_interval_s(prev, "2025-06-02T08:30:00") == 12 * 3600


def test_surface_interval_none_when_too_long_overlapping_or_missing():
    prev = {"start_local": "2025-06-01T09:00:00", "duration_s": 3000}
    assert sheet.surface_interval_s(prev, "2025-06-03T09:00:00") is None
    assert sheet.surface_interval_s(prev, "2025-06-01T09:10:00") is None
    assert sheet.surface_interval_s(None, "2025-06-01T09:10:00") is None
    assert sheet.surface_interval_s({"start_local": "bad", "duration_s": 1}, "x") is None
    no_duration = {"start_local": "2025-06-01T09:00:00", "duration_s": None}
    assert sheet.surface_interval_s(no_duration, "2025-06-01T10:00:00") == 3600


@pytest.mark.parametrize(
    "s, text", [(None, "—"), (0, "0:00"), (59, "0:00"), (3600 + 25 * 60, "1:25"), (95 * 60, "1:35")]
)
def test_hm(s, text):
    assert sheet.hm(s) == text


def test_minutes():
    assert sheet.minutes(2400) == "40 min"
    assert sheet.minutes(2430) == "41 min"
    assert sheet.minutes(None) == "—"


def test_moon_path_new_and_full():
    # new moon: the lit shape has zero width; full: a whole disc
    new = sheet.moon_lit_path(0.0, 10)
    full = sheet.moon_lit_path(0.5, 10)
    assert new.startswith("M0,-10") and "A10.00,10 0 0 0" in new
    assert "A10.00,10 0 0 0" in full and full.startswith("M0,-10 A10,10 0 0 0 0,10")


def test_moon_path_quarters_have_a_straight_terminator():
    first = sheet.moon_lit_path(0.25, 10)
    assert "A0.00,10" in first and "A10,10 0 0 1 0,10" in first  # lit on the right
    last = sheet.moon_lit_path(0.75, 10)
    assert "A10,10 0 0 0 0,10" in last  # lit on the left


@pytest.mark.parametrize(
    "phase, name",
    [(0.0, "New moon"), (0.02, "New moon"), (0.98, "New moon"), (0.13, "Waxing crescent"),
     (0.25, "First quarter"), (0.37, "Waxing gibbous"), (0.5, "Full moon"),
     (0.62, "Waning gibbous"), (0.75, "Last quarter"), (0.87, "Waning crescent")],
)
def test_moon_name(phase, name):
    assert sheet.moon_name(phase) == name


@pytest.mark.parametrize(
    "kd, label",
    [(0.03, "very clear"), (0.07, "clear"), (0.15, "moderate"), (0.4, "turbid"), (None, None)],
)
def test_clarity_label(kd, label):
    assert sheet.clarity_label(kd) == label


@pytest.mark.parametrize(
    "alert, level",
    [("No Stress", 0), ("Bleaching Watch", 1), ("Bleaching Warning", 2), ("Alert Level 1", 3),
     ("Alert Level 2", 4), ("Alert Level 5", 7), (None, None), ("weird", None)],
)
def test_bleaching_level(alert, level):
    assert sheet.bleaching_level(alert) == level


def test_sources_lines_handles_strings_dicts_and_garbage():
    raw = '{"sst_c": {"dataset": "NOAA OISST", "date": "2025-06-01"}, "moon_phase": "computed"}'
    assert sheet.sources_lines(raw) == [
        ("Moon phase", "computed"),
        ("SST", "NOAA OISST, 2025-06-01"),
    ]
    assert sheet.sources_lines("nope") == []
    assert sheet.sources_lines("[1]") == []


def test_compass():
    assert sheet.compass(0) == "N"
    assert sheet.compass(44) == "NE"
    assert sheet.compass(181) == "S"
    assert sheet.compass(350) == "N"
    assert sheet.compass(None) == ""


def test_tag_list():
    assert sheet.tag_list(" wreck, night ,, Wreck") == ["wreck", "night"]
    assert sheet.tag_list("") == []


def test_long_date_and_clock():
    assert sheet.long_date("2025-03-01T11:30:00") == "Sat 1 Mar 2025"
    assert sheet.clock("2025-03-01T11:30:00") == "11:30"
    assert sheet.long_date("garbage") == "garbage"
    assert sheet.clock("garbage") == ""


@pytest.mark.parametrize(
    "starts, text",
    [
        ([], ""),
        (["2025-03-01T09:00:00"], "1 Mar 2025"),
        (["2025-03-08T09:00:00", "2025-03-01T09:00:00", "2025-03-01T14:00:00"], "1 – 8 Mar 2025"),
        (["2025-02-27T09:00:00", "2025-03-02T09:00:00"], "27 Feb – 2 Mar 2025"),
        (["2024-12-30T09:00:00", "2025-01-02T09:00:00"], "30 Dec 2024 – 2 Jan 2025"),
    ],
)
def test_date_range(starts, text):
    assert sheet.date_range(starts) == text
