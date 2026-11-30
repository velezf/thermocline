"""Pure helpers: moon phase/illumination and the Coral Reef Watch alert classifier."""

import math
from datetime import UTC, datetime

import pytest

from thermocline.ocean.bleaching import baa_to_alert, dhw_to_alert
from thermocline.ocean.moon import moon_phase


def circular_gap(a, b):
    d = abs(a - b) % 1.0
    return min(d, 1.0 - d)


# Eclipses pin the syzygies to the minute: a solar eclipse is a new moon, a total lunar
# eclipse a full moon.
NEW_MOONS = [
    datetime(2024, 4, 8, 18, 21, tzinfo=UTC),  # total solar eclipse, North America
    datetime(2017, 8, 21, 18, 30, tzinfo=UTC),  # total solar eclipse, United States
]
FULL_MOONS = [
    datetime(2025, 3, 14, 6, 55, tzinfo=UTC),  # total lunar eclipse
    datetime(2022, 11, 8, 11, 2, tzinfo=UTC),  # total lunar eclipse
]


@pytest.mark.parametrize("when", NEW_MOONS)
def test_new_moon(when):
    phase, illumination = moon_phase(when)
    assert circular_gap(phase, 0.0) < 0.01
    assert illumination < 0.005


@pytest.mark.parametrize("when", FULL_MOONS)
def test_full_moon(when):
    phase, illumination = moon_phase(when)
    assert abs(phase - 0.5) < 0.01
    assert illumination > 0.995


def test_waxing_quarter_a_week_after_new_moon():
    phase, illumination = moon_phase(datetime(2024, 4, 15, 19, 0, tzinfo=UTC))
    assert 0.2 < phase < 0.3
    assert 0.4 < illumination < 0.6


def test_phase_is_in_range_over_a_month():
    for day in range(1, 31):
        phase, illumination = moon_phase(datetime(2023, 1, day, 12, tzinfo=UTC))
        assert 0.0 <= phase < 1.0
        assert 0.0 <= illumination <= 1.0
        # Illumination follows the phase: (1 - cos(2 pi phase)) / 2, within a few %.
        assert abs(illumination - (1 - math.cos(2 * math.pi * phase)) / 2) < 0.03


def test_naive_datetime_is_treated_as_utc():
    naive = datetime(2025, 3, 14, 6, 55)
    assert moon_phase(naive) == moon_phase(naive.replace(tzinfo=UTC))


# --- Coral Reef Watch alert levels --------------------------------------------------


@pytest.mark.parametrize(
    "dhw, hotspot, expected",
    [
        (None, None, "No Stress"),
        (float("nan"), 2.0, "No Stress"),
        (3.0, 0.0, "No Stress"),
        (3.0, 0.5, "Bleaching Watch"),
        (2.0, 1.2, "Bleaching Warning"),
        (4.0, 1.2, "Alert Level 1"),
        (8.0, 1.2, "Alert Level 2"),
        (12.5, 1.2, "Alert Level 3"),
        (16.0, 1.2, "Alert Level 4"),
        (20.0, 1.2, "Alert Level 5"),
        # Without HotSpot the Watch/Warning split cannot be resolved.
        (0.0, None, "Bleaching Watch"),
        (3.9, None, "Bleaching Warning"),
        (9.0, None, "Alert Level 2"),
        (9.0, float("nan"), "Alert Level 2"),
    ],
)
def test_dhw_to_alert(dhw, hotspot, expected):
    assert dhw_to_alert(dhw, hotspot) == expected


@pytest.mark.parametrize(
    "baa, dhw, hotspot, expected",
    [
        (0, 9.0, 2.0, "No Stress"),  # NOAA's own code wins below the cap
        (1, None, None, "Bleaching Watch"),
        (2, None, None, "Bleaching Warning"),
        (3, None, None, "Alert Level 1"),
        (4, 6.0, 1.5, "Alert Level 2"),  # capped code, DHW does not lower it
        (4, 13.0, 1.5, "Alert Level 3"),  # capped code extended from DHW
        (4, 25.0, 1.5, "Alert Level 5"),
        (None, 9.0, 2.0, "Alert Level 2"),  # missing BAA falls back to DHW
        (251, 2.0, 1.1, "Bleaching Warning"),  # fill value / unknown code
        (float("nan"), None, None, "No Stress"),
    ],
)
def test_baa_to_alert(baa, dhw, hotspot, expected):
    assert baa_to_alert(baa, dhw, hotspot) == expected
