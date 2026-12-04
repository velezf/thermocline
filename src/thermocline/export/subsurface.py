"""The whole log as Subsurface XML (``.ssrf``, divelog version 3), ADR 0023. No Flask here.

Element and attribute shapes mirror what Subsurface itself writes (``save-xml.cpp``; checked
against a Subsurface 2026 export): durations ``"45:00 min"``, depths ``"21.4 m"``,
temperatures ``"26.5 C"``, pressures ``"200.0 bar"``, percentages ``"32.0%"``, site uuids as
space-padded hex and ``gps="lat lon"``. Fields Subsurface has no slot for go where it keeps
extras: ``<extradata>`` on the dive computer (serial, visibility in metres, entry) and the
site ``description`` (kind, wishlist). Conditions snapshots are derived data and are not
exported; raw computer logs stay in the database and its backups.
"""

from __future__ import annotations

import json
import sqlite3
import xml.etree.ElementTree as ET
import zlib

from thermocline.api.dives import is_manual

# Subsurface's divecomputer model for a dive entered by hand (`manual_dc_name` in its
# core/divecomputer.cpp); it treats a dive with this model as manually added.
SUBSURFACE_MANUAL_MODEL = "manually added dive"

DIVEMODES = {"ccr": "CCR", "scr": "PSCR", "freedive": "Freedive"}


def tag_list(tags: str | None) -> list[str]:
    """``dive.tags`` (comma-separated) as distinct, trimmed tags in their first spelling."""
    seen: dict[str, str] = {}
    for t in (tags or "").split(","):
        if t.strip():
            seen.setdefault(t.strip().lower(), t.strip())
    return list(seen.values())


AIR_O2 = 0.21


def milli(value: float, unit: str) -> str:
    """A value with Subsurface's milli precision: trailing zeros trimmed, one decimal kept."""
    text = f"{round(float(value), 3):.3f}".rstrip("0")
    return f"{text}0 {unit}" if text.endswith(".") else f"{text} {unit}"


def duration(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 60}:{s % 60:02d} min"


def percent(fraction: float) -> str:
    return f"{fraction * 100:.1f}%"


def site_uuid(site_id: int) -> int:
    """A stable, non-zero 32-bit uuid per site, unlikely to collide with Subsurface's own."""
    return zlib.crc32(f"thermocline-site:{site_id}".encode()) or 1


def _uuid_attr(site_id: int) -> str:
    return f"{site_uuid(site_id):8x}"


def _set(el: ET.Element, key: str, value) -> None:
    if value not in (None, ""):
        el.set(key, str(value))


def _text(parent: ET.Element, tag: str, value: str | None) -> None:
    if value:
        ET.SubElement(parent, tag).text = value


def _site(parent: ET.Element, s: sqlite3.Row) -> None:
    el = ET.SubElement(
        parent,
        "site",
        uuid=_uuid_attr(s["id"]),
        name=s["name"],
        gps=f"{s['lat']:.6f} {s['lon']:.6f}",
    )
    desc = " · ".join(
        x
        for x in (s["kind"] if s["kind"] != "other" else "", "wishlist" if s["wishlist"] else "")
        if x
    )
    _set(el, "description", desc)
    _text(el, "notes", s["notes"])


def _cylinders(dive_el: ET.Element, d: sqlite3.Row) -> None:
    try:
        gases = [g for g in json.loads(d["gases_json"] or "[]") if isinstance(g, dict)]
    except ValueError:
        gases = []
    has_tank = d["tank"] or d["start_pressure_bar"] is not None or d["end_pressure_bar"] is not None
    if not gases and has_tank:
        gases = [{"o2": AIR_O2}]
    for i, g in enumerate(gases):
        cyl = ET.SubElement(dive_el, "cylinder")
        o2, he = float(g.get("o2") or AIR_O2), float(g.get("he") or 0)
        if i == 0:
            _set(cyl, "description", d["tank"])
        if round(o2, 3) != AIR_O2 or he:
            cyl.set("o2", percent(o2))
        if he:
            cyl.set("he", percent(he))
        if i == 0 and d["start_pressure_bar"] is not None:
            cyl.set("start", milli(d["start_pressure_bar"], "bar"))
        if i == 0 and d["end_pressure_bar"] is not None:
            cyl.set("end", milli(d["end_pressure_bar"], "bar"))


def _sample(dc: ET.Element, s: sqlite3.Row) -> None:
    el = ET.SubElement(dc, "sample", time=duration(s["t_s"]))
    if s["depth_m"] is not None:
        el.set("depth", milli(s["depth_m"], "m"))
    if s["temp_c"] is not None:
        el.set("temp", milli(s["temp_c"], "C"))
    if s["pressure_bar"] is not None:
        el.set("pressure", milli(s["pressure_bar"], "bar"))
    if s["ppo2"] is not None:
        el.set("po2", f"{s['ppo2']:.2f} bar")
    if s["cns"] is not None:
        el.set("cns", f"{round(s['cns'] * 100)}%")
    if s["ndl_s"] is not None:
        el.set("ndl", duration(s["ndl_s"]))
    if s["deco_stop_m"] is not None:
        el.set("stopdepth", milli(s["deco_stop_m"], "m"))
        el.set("in_deco", "1")
    if s["tts_s"] is not None:
        el.set("tts", duration(s["tts_s"]))


def _dive(parent: ET.Element, d: sqlite3.Row, samples: list[sqlite3.Row]) -> None:
    date, _, time = d["start_local"].partition("T")
    el = ET.SubElement(parent, "dive")
    _set(el, "number", d["dive_number"])
    if d["site_id"] is not None:
        el.set("divesiteid", _uuid_attr(d["site_id"]))
    el.set("date", date)
    el.set("time", time[:8])
    if d["duration_s"] is not None:
        el.set("duration", duration(d["duration_s"]))
    if d["rating"]:
        el.set("rating", str(d["rating"]))
    _set(el, "tags", ", ".join(tag_list(d["tags"])))
    _text(el, "buddy", d["buddy"])
    _text(el, "divemaster", d["divemaster"])
    _text(el, "notes", d["journal"])
    _text(el, "suit", d["suit"])
    _cylinders(el, d)
    if d["weight_kg"] is not None:
        ET.SubElement(el, "weightsystem", weight=milli(d["weight_kg"], "kg"), description="")

    if is_manual(d):  # entered by hand (ADR 0052): Subsurface's own mark for such a dive
        model = SUBSURFACE_MANUAL_MODEL
    else:
        model = " ".join(x for x in (d["computer_vendor"], d["computer_model"]) if x)
    dc = ET.SubElement(el, "divecomputer")
    _set(dc, "model", model)
    _set(dc, "dctype", DIVEMODES.get(d["dive_mode"] or ""))
    if d["max_depth_m"] is not None or d["avg_depth_m"] is not None:
        depth = ET.SubElement(dc, "depth")
        if d["max_depth_m"] is not None:
            depth.set("max", milli(d["max_depth_m"], "m"))
        if d["avg_depth_m"] is not None:
            depth.set("mean", milli(d["avg_depth_m"], "m"))
    if d["min_temp_c"] is not None:
        ET.SubElement(dc, "temperature", water=milli(d["min_temp_c"], "C"))
    if d["surface_pressure_bar"] is not None:
        ET.SubElement(dc, "surface", pressure=milli(d["surface_pressure_bar"], "bar"))
    for key, value in (
        ("Serial", d["computer_serial"]),
        ("Visibility", milli(d["visibility_m"], "m") if d["visibility_m"] is not None else None),
        ("Entry", d["entry"]),
    ):
        if value:
            ET.SubElement(dc, "extradata", key=key, value=str(value))
    for s in samples:
        _sample(dc, s)


def build_ssrf(conn: sqlite3.Connection, owner: int) -> tuple[bytes, int]:
    """``(document, number of dives)``: ``owner``'s dives and trips, and their sites (created,
    dived or noted by them, ADR 0055) with their own wishlist flag and notes."""
    conn.row_factory = sqlite3.Row
    root = ET.Element("divelog", program="thermocline", version="3")
    sites = ET.SubElement(root, "divesites")
    for s in conn.execute(
        """
        SELECT site.*, COALESCE(n.wishlist, 0) AS wishlist, COALESCE(n.notes, '') AS notes
        FROM site LEFT JOIN site_note n ON n.site_id = site.id AND n.user_id = ?1
        WHERE (site.visibility = 'shared' OR site.created_by = ?1)
          AND (site.created_by = ?1 OR n.site_id IS NOT NULL
               OR site.id IN (SELECT site_id FROM dive WHERE user_id = ?1))
        ORDER BY site.id
        """,
        (owner,),
    ):
        _site(sites, s)
    dives_el = ET.SubElement(root, "dives")
    samples: dict[int, list] = {}
    for s in conn.execute("SELECT * FROM sample WHERE user_id = ? ORDER BY dive_id, t_s", (owner,)):
        samples.setdefault(s["dive_id"], []).append(s)
    trips = {t["id"]: t for t in conn.execute("SELECT * FROM trip WHERE user_id = ?", (owner,))}
    trip_els: dict[int, ET.Element] = {}
    dives = conn.execute(
        "SELECT * FROM dive WHERE user_id = ? ORDER BY start_local, id", (owner,)
    ).fetchall()
    for d in dives:
        parent = dives_el
        trip = trips.get(d["trip_id"])
        if trip is not None:
            if trip["id"] not in trip_els:  # the trip starts at its first dive
                date, _, time = d["start_local"].partition("T")
                t = ET.SubElement(dives_el, "trip", date=date, time=time[:8], location=trip["name"])
                _text(t, "notes", trip["journal"])
                trip_els[trip["id"]] = t
            parent = trip_els[trip["id"]]
        _dive(parent, d, samples.get(d["id"], []))
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), len(dives)
