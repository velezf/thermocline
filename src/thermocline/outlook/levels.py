"""The dive outlook's levels and the one table of thresholds that sets them (ADR 0050).

``THRESHOLDS`` is the authority for the numbers: each factor and way in has three values, the
starts of levels 2, 3 and 4. Wind and current are in knots, waves in metres; values arrive
in SI and are converted here. The ADR gives each row's rationale.
"""

from __future__ import annotations

from collections.abc import Iterable

MS_TO_KN = 1.943844492

# Frank's words, verbatim (2026-12-02).
LEVELS = {
    1: "Sunday afternoons and wide boulevards",
    2: "Sporty",
    3: "Expect to self-rescue",
    4: "Navy SEALs would shit their pants",
}

# How wind or waves meet the site (outlook/exposure.py ``relation``): from open water
# ("onshore"), partly sheltered, or from land ("offshore"). No exposure counts as onshore.
THRESHOLDS = {
    "wind": {  # knots, 10 m sustained
        "onshore": (12, 18, 25),
        "partial": (15, 22, 30),
        "offshore": (20, 28, 35),
    },
    "waves": {  # metres, significant wave height
        "onshore": (0.6, 1.2, 2.0),
        "partial": (1.0, 2.0, 3.0),
        "offshore": (2.0, 3.5, 5.0),
    },
    "current": {  # knots, surface
        "any": (0.5, 1.0, 2.0),
    },
}
# A swell at least this long (peak period, seconds) raises the waves' level by one, from Sporty.
LONG_PERIOD_S = 11


def _level(value: float, steps: tuple) -> int:
    return 1 + sum(value >= step for step in steps)


def _row(factor: str, exposure: str | None) -> tuple:
    rows = THRESHOLDS[factor]
    return rows.get(exposure) or rows["onshore"]


def wind_level(speed_ms: float, exposure: str | None) -> int:
    return _level(speed_ms * MS_TO_KN, _row("wind", exposure))


def wave_level(height_m: float, period_s: float | None, exposure: str | None) -> int:
    level = _level(height_m, _row("waves", exposure))
    if level >= 2 and period_s is not None and period_s >= LONG_PERIOD_S:
        level = min(4, level + 1)
    return level


def is_long_period(height_m: float, period_s: float | None, exposure: str | None) -> bool:
    """Whether the long-period rule raised the waves' level."""
    return wave_level(height_m, period_s, exposure) > wave_level(height_m, None, exposure)


def current_level(speed_ms: float) -> int:
    return _level(speed_ms * MS_TO_KN, THRESHOLDS["current"]["any"])


def day_level(levels: Iterable[int]) -> int | None:
    """The worst factor sets the day; None without any factor."""
    return max(levels, default=None)
