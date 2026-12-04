"""Pure helpers behind the logbook sheet (thermocline.logbook.sheet)."""

import json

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
    [
        (0.0, "New moon"),
        (0.02, "New moon"),
        (0.98, "New moon"),
        (0.13, "Waxing crescent"),
        (0.25, "First quarter"),
        (0.37, "Waxing gibbous"),
        (0.5, "Full moon"),
        (0.62, "Waning gibbous"),
        (0.75, "Last quarter"),
        (0.87, "Waning crescent"),
    ],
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
    [
        ("No Stress", 0),
        ("Bleaching Watch", 1),
        ("Bleaching Warning", 2),
        ("Alert Level 1", 3),
        ("Alert Level 2", 4),
        ("Alert Level 5", 7),
        (None, None),
        ("weird", None),
    ],
)
def test_bleaching_level(alert, level):
    assert sheet.bleaching_level(alert) == level


# The shape thermocline.ocean.conditions writes to conditions_snapshot.sources_json
# (trimmed from a real capture): per value a dataset, the data date, the query URL, the
# grid cell, and sometimes a note, a fallback trail or the bleaching inputs.
U_SST = "https://coastwatch.pfeg.noaa.gov/erddap/griddap/jplMURSST41.json?analysed_sst%5B(x)%5D"
U_SSH = "https://coastwatch.pfeg.noaa.gov/erddap/griddap/nesdisSSH1day.json?ugos%5B(x)%5D"
U_CHL = "https://coastwatch.pfeg.noaa.gov/erddap/griddap/chlaGapfilled.json?chlor_a%5B(x)%5D"
U_KD = "https://coastwatch.pfeg.noaa.gov/erddap/griddap/kd490.json?kd_490%5B(x)%5D"
U_BAA = "https://coastwatch.noaa.gov/erddap/griddap/noaacrwbaa7dDaily.json?bleaching%5B(x)%5D"
CURRENT = {
    "dataset": "nesdisSSH1day",
    "date_used": "2024-05-18",
    "url": U_SSH,
    "lat": 25.125,
    "lon": -80.375,
    "note": "geostrophic velocity from satellite altimetry",
}
MOON = {
    "dataset": "local astronomy",
    "date_used": "2024-05-18",
    "url": None,
    "time_used": "2024-05-18T14:47:00",
    "note": "computed locally (Meeus)",
}
SNAPSHOT_SOURCES = {
    "bleaching_alert": {
        "dataset": "noaacrwbaa7dDaily",
        "date_used": "2024-05-18",
        "url": U_BAA,
        "method": "baa_to_alert (CRW 5-level)",
        "inputs": {"baa": 0.0, "dhw": 0.0, "hotspot": -0.23},
        "input_sources": {"baa": {"dataset": "noaacrwbaa7dDaily", "url": U_BAA}},
    },
    "chlorophyll_mg_m3": {
        "dataset": "chlaGapfilled",
        "date_used": "2024-05-16",
        "url": U_CHL,
        "lat": 25.04,
        "lon": -80.375,
        "tried": [{"dataset": "chlaNRT", "reason": "HTML error page", "url": U_CHL}],
    },
    "current_dir_deg": dict(CURRENT),
    "current_speed_ms": dict(CURRENT),
    "kd490_per_m": {
        "dataset": None,
        "date_used": None,
        "url": U_KD,
        "reason": "no valid value within 2 cells and 2 days (land, cloud or ice)",
        "tried": [{"dataset": "kd490", "reason": "no valid value", "url": U_KD}],
    },
    "moon_illumination": dict(MOON),
    "moon_phase": dict(MOON),
    "sst_c": {
        "dataset": "jplMURSST41",
        "date_used": "2024-05-18",
        "url": U_SST,
        "lat": 25.01,
        "lon": -80.38,
    },
}


def line(label, dataset, url=None, date=None, note=None, reason=None):
    return {
        "label": label,
        "dataset": dataset,
        "url": url,
        "date": date,
        "note": note,
        "reason": reason,
    }


def test_sources_lines_one_line_per_value_in_sheet_order():
    """Speed and direction share a source, as do moon phase and illumination: one line
    each. Grid cells, fallback trails, bleaching inputs and the method stay in the
    stored JSON (and the API); the sheet shows label, dataset (linked) and notes."""
    got = sheet.sources_lines(json.dumps(SNAPSHOT_SOURCES), "2024-05-18")
    assert got == [
        line("Sea surface", "jplMURSST41", U_SST),
        line("Current", "nesdisSSH1day", U_SSH, note=CURRENT["note"]),
        line("Chlorophyll", "chlaGapfilled", U_CHL, date="2024-05-16"),
        line("Clarity (Kd490)", None, U_KD, reason=SNAPSHOT_SOURCES["kd490_per_m"]["reason"]),
        line("Moon", "local astronomy", note=MOON["note"]),
        line("Bleaching alert", "noaacrwbaa7dDaily", U_BAA),
    ]


def test_sources_lines_dates_only_values_from_another_day():
    raw = json.dumps({"sst_c": {"dataset": "mur", "date_used": "2024-05-18", "url": None}})
    assert sheet.sources_lines(raw, "2024-05-18")[0]["date"] is None
    assert sheet.sources_lines(raw, "2024-05-20")[0]["date"] == "2024-05-18"
    assert sheet.sources_lines(raw)[0]["date"] == "2024-05-18"  # no dive day: always dated


def test_sources_lines_link_only_http_urls():
    raw = json.dumps(
        {
            "sst_c": {"dataset": "a", "date_used": "2024-05-18", "url": "javascript:alert(1)"},
            "wave_height_m": {"dataset": "b", "date_used": "2024-05-18", "url": "http://x.org/q"},
        }
    )
    got = sheet.sources_lines(raw, "2024-05-18")
    assert [g["url"] for g in got] == [None, "http://x.org/q"]


def test_sources_lines_strings_unknown_keys_and_garbage():
    raw = json.dumps(
        {"tide_m": {"dataset": "tides", "date_used": "2024-05-18"}, "moon_phase": "computed"}
    )
    assert sheet.sources_lines(raw, "2024-05-18") == [
        line("Moon", "computed"),
        line("Tide m", "tides"),
    ]
    assert sheet.sources_lines("nope") == []
    assert sheet.sources_lines("[1]") == []
    assert sheet.sources_lines(None) == []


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


# ---------------------------------------------------------------- tags and courses


def test_tag_counts_most_used_first_first_spelling_kept():
    got = sheet.tag_counts(["boat", "Boat, night", "", None, "night, macro", "Macro, boat"])
    assert got == [
        {"tag": "boat", "count": 3},
        {"tag": "macro", "count": 2},
        {"tag": "night", "count": 2},
    ]


def test_tag_counts_ties_by_name_and_a_dive_counts_once():
    got = sheet.tag_counts(["night, Night", "wreck", "Night"])
    assert got == [{"tag": "night", "count": 2}, {"tag": "wreck", "count": 1}]
    assert sheet.tag_counts([]) == []


def test_group_runs_groups_consecutive_dives_of_one_trip_or_course():
    order = [10, 9, 8, 7, 6, 5]
    course_of = {9: 1, 8: 1, 6: 1, 5: 2}
    assert sheet.group_runs(order, course_of) == [
        (None, [10]),
        (1, [9, 8]),
        (None, [7]),
        (1, [6]),
        (2, [5]),
    ]
    assert sheet.group_runs([], {}) == []
    assert sheet.group_runs([3, 2], {}) == [(None, [3, 2])]


# ---------------------------------------------------------------- site areas


def test_site_groups_country_then_area_then_site():
    rows = [
        {
            "id": 1,
            "name": "Molasses Reef",
            "area": "Key Largo",
            "country": "United States",
            "dive_count": 6,
        },
        {
            "id": 2,
            "name": "Christ of the Abyss",
            "area": "key largo",
            "country": "United States",
            "dive_count": 2,
        },
        {
            "id": 3,
            "name": "Salt Pier",
            "area": "Bonaire",
            "country": "Netherlands",
            "dive_count": 4,
        },
        {"id": 4, "name": "Lake Allure", "area": "", "country": "United States", "dive_count": 6},
        {"id": 5, "name": "Mystery", "area": "", "country": "", "dive_count": 0},
    ]
    groups = sheet.site_groups(rows)
    assert [(g["country"], g["sites"], g["dives"]) for g in groups] == [
        ("Netherlands", 1, 4),
        ("United States", 3, 14),
        ("", 1, 0),
    ]
    us = groups[1]
    # areas in name order, one spelling (the first seen), "no area" last; sites by name
    assert [(a["area"], [s["name"] for s in a["sites"]], a["dives"]) for a in us["areas"]] == [
        ("Key Largo", ["Christ of the Abyss", "Molasses Reef"], 8),
        ("", ["Lake Allure"], 6),
    ]
    assert sheet.site_groups([]) == []
