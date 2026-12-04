"""Pure helpers for the logbook sheet (no Flask, no database).

Values stay SI here; display-unit conversion happens in the browser (static/js/units.js).
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime

# A surface interval longer than this is "a new day of diving", not shown.
MAX_SURFACE_INTERVAL_S = 24 * 3600


# ---------------------------------------------------------------- gases


def gas_label(gas: dict) -> str:
    """A diver's name for a mix: Air, EAN32, Oxygen, Trimix 18/45, Heliox 10/90."""
    o2 = float(gas.get("o2") or 0)
    he = float(gas.get("he") or 0)
    if o2 > 1 or he > 1:  # some sources store percent
        o2, he = o2 / 100, he / 100
    o2p, hep = round(o2 * 100), round(he * 100)
    if hep:
        return f"Heliox {o2p}/{hep}" if o2p + hep >= 100 else f"Trimix {o2p}/{hep}"
    if o2p == 21:
        return "Air"
    if o2p == 100:
        return "Oxygen"
    return f"EAN{o2p}"


def gas_labels(gases_json: str | None) -> list[str]:
    try:
        gases = json.loads(gases_json or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(gases, list):
        return []
    return [
        gas_label(g) for g in gases if isinstance(g, dict) and isinstance(g.get("o2"), (int, float))
    ]


# ---------------------------------------------------------------- time


def _parse(ts: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(ts) if ts else None
    except (TypeError, ValueError):
        return None


def surface_interval_s(prev, start_local: str) -> int | None:
    """Seconds between the end of ``prev`` and ``start_local``, if within a day of diving."""
    if not prev:
        return None
    prev_start, start = _parse(prev["start_local"]), _parse(start_local)
    if prev_start is None or start is None:
        return None
    gap = (start - prev_start).total_seconds() - (prev["duration_s"] or 0)
    if gap < 0 or gap > MAX_SURFACE_INTERVAL_S:
        return None
    return int(gap)


def long_date(ts: str) -> str:
    """``Sat 1 Mar 2025``; unparseable input is returned as is."""
    d = _parse(ts)
    return f"{d:%a} {d.day} {d:%b %Y}" if d else (ts or "")


def clock(ts: str) -> str:
    d = _parse(ts)
    return f"{d:%H:%M}" if d else ""


def date_range(starts) -> str:
    """``1 – 8 Mar 2025``, ``27 Feb – 2 Mar 2025``, ``30 Dec 2024 – 2 Jan 2025``."""
    days = sorted(d.date() for d in map(_parse, starts) if d)
    if not days:
        return ""
    a, b = days[0], days[-1]
    if a == b:
        return f"{a.day} {a:%b %Y}"
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day} – {b.day} {b:%b %Y}"
    if a.year == b.year:
        return f"{a.day} {a:%b} – {b.day} {b:%b %Y}"
    return f"{a.day} {a:%b %Y} – {b.day} {b:%b %Y}"


def hm(seconds: float | None) -> str:
    """``h:mm`` (floored to the minute)."""
    if seconds is None:
        return "—"
    minutes = int(seconds) // 60
    return f"{minutes // 60}:{minutes % 60:02d}"


def minutes(seconds: float | None) -> str:
    return "—" if seconds is None else f"{int(seconds / 60 + 0.5)} min"


# ---------------------------------------------------------------- moon

MOON_NAMES = (
    "New moon",
    "Waxing crescent",
    "First quarter",
    "Waxing gibbous",
    "Full moon",
    "Waning gibbous",
    "Last quarter",
    "Waning crescent",
)


def moon_name(phase: float) -> str:
    return MOON_NAMES[int((phase % 1 + 1 / 16) * 8) % 8]


def moon_lit_path(phase: float, r: int = 10) -> str:
    """SVG path (centred on 0,0) of the lit part of the moon. 0 = new, 0.5 = full.

    Half the limb on the lit side, closed by the terminator: an elliptical arc whose
    x-radius is ``r * |cos(2*pi*phase)|``, bulging toward or away from the lit side.
    """
    p = phase % 1
    waxing = p < 0.5
    rx = r * abs(math.cos(2 * math.pi * p))
    limb_sweep = 1 if waxing else 0  # 1 = clockwise from the top = the right half
    terminator_right = p < 0.25 or 0.5 <= p < 0.75
    term_sweep = 0 if terminator_right else 1
    return f"M0,-{r} A{r},{r} 0 0 {limb_sweep} 0,{r} A{rx:.2f},{r} 0 0 {term_sweep} 0,-{r} Z"


# ---------------------------------------------------------------- ocean


def clarity_label(kd490: float | None) -> str | None:
    """Rough water-clarity words for diffuse attenuation at 490 nm (per metre)."""
    if kd490 is None:
        return None
    if kd490 < 0.05:
        return "very clear"
    if kd490 < 0.1:
        return "clear"
    if kd490 < 0.2:
        return "moderate"
    return "turbid"


def bleaching_level(alert: str | None) -> int | None:
    """NOAA Coral Reef Watch alert label -> 0 (No Stress) .. 7 (Alert Level 5)."""
    if not alert:
        return None
    a = alert.strip().lower()
    fixed = {"no stress": 0, "bleaching watch": 1, "bleaching warning": 2}
    if a in fixed:
        return fixed[a]
    m = re.fullmatch(r"alert level (\d)", a)
    return 2 + int(m.group(1)) if m else None


# Snapshot field -> its label in the conditions grid, in grid order. Fields that share a
# label (current speed/direction, moon phase/illumination) come from one source.
SOURCE_LABELS = {
    "sst_c": "Sea surface",
    "current_speed_ms": "Current",
    "current_dir_deg": "Current",
    "chlorophyll_mg_m3": "Chlorophyll",
    "kd490_per_m": "Clarity (Kd490)",
    "wave_height_m": "Waves",
    "moon_phase": "Moon",
    "moon_illumination": "Moon",
    "dhw_c_weeks": "Heat stress (DHW)",
    "bleaching_alert": "Bleaching alert",
}


def _http_url(url) -> str | None:
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else None


def sources_lines(sources_json: str | None, dive_day: str | None = None) -> list[dict]:
    """One line per value for the sheet, from ``conditions_snapshot.sources_json``.

    Each line is ``{label, dataset, url, date, note, reason}``: ``dataset`` is None when
    no value could be had (``reason`` says why); ``date`` is set only when the data is
    from another day than ``dive_day`` (a nearest-day value); ``url`` is the query, kept
    only if http(s). Grid cells, fallback trails and bleaching inputs stay in the JSON.
    Lines follow the grid order; fields sharing a label and dataset become one line.
    """
    try:
        sources = json.loads(sources_json or "{}")
    except (TypeError, ValueError):
        return []
    if not isinstance(sources, dict):
        return []
    order = list(dict.fromkeys(SOURCE_LABELS.values()))
    lines: dict[tuple, dict] = {}
    for key, value in sources.items():
        label = SOURCE_LABELS.get(key, key.replace("_", " ").capitalize())
        src = value if isinstance(value, dict) else {"dataset": str(value)}
        dataset, date_used = src.get("dataset"), src.get("date_used")
        lines.setdefault(
            (label, dataset, date_used),
            {
                "label": label,
                "dataset": dataset,
                "url": _http_url(src.get("url")),
                "date": date_used if date_used and date_used != dive_day else None,
                "note": src.get("note"),
                "reason": src.get("reason") if dataset is None else None,
            },
        )

    def rank(line: dict):
        known = line["label"] in order
        return (not known, order.index(line["label"]) if known else 0, line["label"])

    return sorted(lines.values(), key=rank)


COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def compass(deg: float | None) -> str:
    return "" if deg is None else COMPASS[int((deg % 360) / 45 + 0.5) % 8]


# ---------------------------------------------------------------- tags


def tag_list(tags: str | None) -> list[str]:
    seen: dict[str, str] = {}
    for t in (tags or "").split(","):
        t = t.strip()
        if t and t.lower() not in seen:
            seen[t.lower()] = t
    return list(seen.values())


def tag_counts(tags_per_dive) -> list[dict]:
    """Your tags across dives: ``[{"tag", "count"}]``, most used first, then by name.

    ``tags_per_dive`` holds each dive's ``dive.tags``; a tag counts once per dive, matched
    in any case, and keeps the first spelling seen.
    """
    spelling: dict[str, str] = {}
    counts: dict[str, int] = {}
    for tags in tags_per_dive:
        for t in tag_list(tags):
            key = t.lower()
            spelling.setdefault(key, t)
            counts[key] = counts.get(key, 0) + 1
    order = sorted(counts, key=lambda k: (-counts[k], k))
    return [{"tag": spelling[k], "count": counts[k]} for k in order]


# ---------------------------------------------------------------- courses


def group_runs(order, group_of: dict) -> list[tuple]:
    """Split dive ids (in list order) into runs: ``[(group id or None, [dive ids])]``.

    ``group_of`` maps a dive id to its trip or course. Consecutive dives of one group form a
    run (one header on the logbook list); dives in no group are runs of ``None``.
    """
    runs: list[tuple] = []
    for dive_id in order:
        group = group_of.get(dive_id)
        if runs and runs[-1][0] == group:
            runs[-1][1].append(dive_id)
        else:
            runs.append((group, [dive_id]))
    return runs


# ---------------------------------------------------------------- site areas


def site_groups(rows) -> list[dict]:
    """Sites grouped Country > Area > Site for the sites page (ADR 0033).

    ``rows``: dicts with ``id, name, area, country, dive_count``. Countries and areas come in
    name order, matched in any case with the first spelling seen, blank ones last; sites by
    name. Each level carries its site and dive counts.
    """
    countries: dict[str, dict] = {}
    for r in rows:
        dives = r.get("dive_count") or 0
        country = (r.get("country") or "").strip()
        c = countries.setdefault(
            country.lower(), {"country": country, "areas": {}, "sites": 0, "dives": 0}
        )
        area = (r.get("area") or "").strip()
        a = c["areas"].setdefault(area.lower(), {"area": area, "sites": [], "dives": 0})
        a["sites"].append(r)
        a["dives"] += dives
        c["sites"] += 1
        c["dives"] += dives

    def order(key: str) -> tuple:
        return (key == "", key)

    out = []
    for ckey in sorted(countries, key=order):
        c = countries[ckey]
        areas = [c["areas"][k] for k in sorted(c["areas"], key=order)]
        for a in areas:
            a["sites"].sort(key=lambda site: (site["name"].lower(), site["id"]))
        out.append({**c, "areas": areas})
    return out
