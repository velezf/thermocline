"""Dive outlook levels: Frank's four labels and the threshold table (ADR 0050)."""

from __future__ import annotations

from thermocline.outlook import levels as L

KN = 1 / 1.943844492  # m/s in one knot


def test_the_labels_are_franks_words_verbatim():
    assert L.LEVELS == {
        1: "Sunday afternoons and wide boulevards",
        2: "Sporty",
        3: "Expect to self-rescue",
        4: "Navy SEALs would shit their pants",
    }


def test_onshore_wind_steps_up_at_each_threshold():
    assert L.wind_level(11.9 * KN, "onshore") == 1
    assert L.wind_level(12.01 * KN, "onshore") == 2
    assert L.wind_level(18.01 * KN, "onshore") == 3
    assert L.wind_level(25.01 * KN, "onshore") == 4


def test_the_same_wind_is_calm_offshore_and_rough_onshore():
    assert L.wind_level(17 * KN, "offshore") == 1
    assert L.wind_level(17 * KN, "partial") == 2
    assert L.wind_level(19 * KN, "onshore") == 3
    assert L.wind_level(19 * KN, "offshore") == 1


def test_wind_with_no_known_exposure_counts_as_onshore():
    assert L.wind_level(19 * KN, None) == L.wind_level(19 * KN, "onshore") == 3


def test_waves_by_height_and_where_they_come_from():
    assert L.wave_level(0.5, 7, "onshore") == 1
    assert L.wave_level(0.6, 7, "onshore") == 2
    assert L.wave_level(1.2, 7, "onshore") == 3
    assert L.wave_level(2.0, 7, "onshore") == 4
    assert L.wave_level(1.5, 7, "partial") == 2
    assert L.wave_level(1.5, 7, "offshore") == 1


def test_a_long_period_swell_raises_the_waves_by_one_from_sporty():
    assert L.wave_level(0.8, 12, "onshore") == 3
    assert L.wave_level(0.5, 14, "onshore") == 1  # calm stays calm
    assert L.wave_level(2.5, 12, "onshore") == 4  # never past 4
    assert L.wave_level(0.8, None, "onshore") == 2  # no period: height alone


def test_current_levels():
    assert L.current_level(0.49 * KN) == 1
    assert L.current_level(0.51 * KN) == 2
    assert L.current_level(1.01 * KN) == 3
    assert L.current_level(2.01 * KN) == 4


def test_the_worst_factor_sets_the_day():
    assert L.day_level([1, 3, 2]) == 3
    assert L.day_level([1]) == 1
    assert L.day_level([]) is None


def test_every_factor_and_exposure_has_three_rising_thresholds():
    for factor, rows in L.THRESHOLDS.items():
        for exposure, steps in rows.items():
            assert len(steps) == 3, (factor, exposure)
            assert list(steps) == sorted(steps) and len(set(steps)) == 3, (factor, exposure)
