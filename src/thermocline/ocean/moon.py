"""Moon phase and illuminated fraction, computed locally (no network).

Low-precision method from Jean Meeus, *Astronomical Algorithms* (2nd ed.): the mean
elongation D, the Sun's mean anomaly M and the Moon's mean anomaly M' (chapter 47),
and the phase-angle series of chapter 48. Accurate to well under 1% in phase, which is
far finer than a dive log needs.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

_UNIX_EPOCH_JD = 2440587.5
_J2000 = 2451545.0


def julian_day(when: datetime) -> float:
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return _UNIX_EPOCH_JD + when.timestamp() / 86400.0


def moon_phase(when: datetime) -> tuple[float, float]:
    """Return ``(phase, illumination)`` for an instant (naive datetimes are UTC).

    ``phase`` runs 0 (new) -> 0.25 (first quarter) -> 0.5 (full) -> 0.75 -> 1;
    ``illumination`` is the lit fraction of the disc, 0..1.
    """
    t = (julian_day(when) - _J2000) / 36525.0
    d = (
        297.8501921 + 445267.1114034 * t - 0.0018819 * t**2
        + t**3 / 545868 - t**4 / 113065000
    )
    m = 357.5291092 + 35999.0502909 * t - 0.0001536 * t**2 + t**3 / 24490000
    mp = (
        134.9633964 + 477198.8675055 * t + 0.0087414 * t**2
        + t**3 / 69699 - t**4 / 14712000
    )
    d, m, mp = (math.radians(x % 360.0) for x in (d, m, mp))
    # Phase angle i (Meeus 48.4), degrees: 0 at full moon, 180 at new moon.
    i = (
        180.0 - math.degrees(d)
        - 6.289 * math.sin(mp)
        + 2.100 * math.sin(m)
        - 1.274 * math.sin(2 * d - mp)
        - 0.658 * math.sin(2 * d)
        - 0.214 * math.sin(2 * mp)
        - 0.110 * math.sin(d)
    )
    illumination = (1 + math.cos(math.radians(i))) / 2
    elongation = (180.0 - i) % 360.0  # 0 new, 180 full, increasing as the moon waxes
    return elongation / 360.0, illumination
