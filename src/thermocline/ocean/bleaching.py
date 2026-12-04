"""NOAA Coral Reef Watch bleaching alert levels.

Ported to plain Python (no pandas) from Frank's El Niño Watch 2026 notebook
(``el-nino-watch-2026/el-nino-watch-2026.qmd``, ``dhw_to_alert`` and ``baa_to_alert``).
The logic is unchanged; only the missing-value test was rewritten.

NOAA CRW Bleaching Alert Area (BAA) definitions (5-level system, December 2023):

    No Stress          HotSpot <= 0
    Bleaching Watch    0 < HotSpot < 1
    Bleaching Warning  HotSpot >= 1 and DHW < 4
    Alert Level 1      HotSpot >= 1 and  4 <= DHW <  8
    Alert Level 2      HotSpot >= 1 and  8 <= DHW < 12
    Alert Level 3      HotSpot >= 1 and 12 <= DHW < 16
    Alert Level 4      HotSpot >= 1 and 16 <= DHW < 20
    Alert Level 5      HotSpot >= 1 and       DHW >= 20

The BAA codes NOAA publishes (Virtual Stations, and the ERDDAP daily 5 km
``bleaching_alert_area`` whose documented range is 0..4) use the legacy 4-level scale
that stops at code 4 = Alert Level 2. A capped code is therefore extended to Levels 3-5
from DHW, and DHW/HotSpot are the fallback when the code is missing.
"""

from __future__ import annotations

import math

BAA_LABELS = {
    0: "No Stress",
    1: "Bleaching Watch",
    2: "Bleaching Warning",
    3: "Alert Level 1",
    4: "Alert Level 2",
}
ALERT_RANK = [
    "No Stress",
    "Bleaching Watch",
    "Bleaching Warning",
    "Alert Level 1",
    "Alert Level 2",
    "Alert Level 3",
    "Alert Level 4",
    "Alert Level 5",
]


def _missing(value) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def dhw_to_alert(dhw, hotspot=None) -> str:
    """Alert level from DHW (degree C-weeks) and HotSpot (degree C).

    Watch vs. Warning is decided by HotSpot reaching the 1 degree C bleaching threshold,
    not by DHW. Once HotSpot >= 1, accumulated DHW sets the level in 4 degree C-week
    steps. Without HotSpot, DHW alone is used and the Watch/Warning split cannot be
    resolved (Watch for DHW = 0, Warning for 0 < DHW < 4).
    """
    if _missing(dhw):
        return "No Stress"
    if not _missing(hotspot):
        if hotspot <= 0:
            return "No Stress"
        if hotspot < 1:
            return "Bleaching Watch"
    elif dhw <= 0:
        return "Bleaching Watch"
    if dhw < 4:
        return "Bleaching Warning"
    if dhw < 8:
        return "Alert Level 1"
    if dhw < 12:
        return "Alert Level 2"
    if dhw < 16:
        return "Alert Level 3"
    if dhw < 20:
        return "Alert Level 4"
    return "Alert Level 5"


def baa_to_alert(baa, dhw=None, hotspot=None) -> str:
    """Alert level preferring NOAA's own BAA code; a capped code (4) is extended to
    Levels 3-5 from DHW; a missing or unknown code falls back to ``dhw_to_alert``."""
    if _missing(baa) or int(baa) not in BAA_LABELS:
        return dhw_to_alert(dhw, hotspot)
    label = BAA_LABELS[int(baa)]
    if int(baa) == 4:
        extended = dhw_to_alert(dhw, hotspot)
        if ALERT_RANK.index(extended) > ALERT_RANK.index(label):
            label = extended
    return label
