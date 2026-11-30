"""Parse aisstream.io messages into vessel updates.

Message envelope (https://aisstream.io/documentation): ``MessageType``, ``MetaData``
(``MMSI``, ``ShipName``, position as ``latitude``/``longitude`` in the live stream or
``Latitude``/``Longitude`` in the documentation example, ``time_utc``) and
``Message.<MessageType>`` with the decoded AIS fields (OpenAPI models in
github.com/aisstream/ais-message-models).

AIS "not available" sentinels: latitude 91, longitude 181, SOG 102.3 kn, COG 360,
true heading 511, ship type 0.
"""

from __future__ import annotations

import json
from typing import Any, NamedTuple

POSITION_TYPES = (
    "PositionReport",
    "StandardClassBPositionReport",
    "ExtendedClassBPositionReport",
)
STATIC_TYPES = ("ShipStaticData", "StaticDataReport")
# What the relay asks aisstream.io for; everything else is ignored anyway.
MESSAGE_TYPES = POSITION_TYPES + STATIC_TYPES


class Update(NamedTuple):
    mmsi: int
    fields: dict[str, Any]


def parse_message(raw: bytes | str | dict) -> Update | None:
    """Return the vessel update carried by one stream message, or None to ignore it."""
    msg = _decode(raw)
    if msg is None:
        return None
    mtype = msg.get("MessageType")
    meta = msg.get("MetaData") or {}
    body = (msg.get("Message") or {}).get(mtype)
    if mtype not in MESSAGE_TYPES or not isinstance(body, dict) or not isinstance(meta, dict):
        return None
    if body.get("Valid") is False:
        return None
    mmsi = _mmsi(meta.get("MMSI", body.get("UserID")))
    if mmsi is None:
        return None

    fields: dict[str, Any] = {}
    if mtype in POSITION_TYPES:
        lat = _first(body.get("Latitude"), meta.get("latitude"), meta.get("Latitude"))
        lon = _first(body.get("Longitude"), meta.get("longitude"), meta.get("Longitude"))
        if not _valid_position(lat, lon):
            return None
        fields.update(
            lat=float(lat),
            lon=float(lon),
            sog_kn=_below(body.get("Sog"), 102.3),
            cog_deg=_below(body.get("Cog"), 360),
            heading_deg=_heading(body.get("TrueHeading")),
        )
        if mtype == "ExtendedClassBPositionReport":
            _set_static(fields, body.get("Name"), body.get("Type"))
    elif mtype == "ShipStaticData":
        _set_static(fields, body.get("Name"), body.get("Type"))
    else:  # StaticDataReport: part A carries the name, part B the ship type
        report_a = body.get("ReportA") or {}
        report_b = body.get("ReportB") or {}
        if report_a.get("Valid"):
            _set_static(fields, report_a.get("Name"), None)
        if report_b.get("Valid"):
            _set_static(fields, None, report_b.get("ShipType"))

    if "name" not in fields:
        name = _clean_name(meta.get("ShipName"))
        if name:
            fields["name"] = name
    if not fields:
        return None
    return Update(mmsi, fields)


def _decode(raw: bytes | str | dict) -> dict | None:
    if isinstance(raw, dict):
        return raw
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        msg = json.loads(raw)
    except (UnicodeDecodeError, ValueError):
        return None
    return msg if isinstance(msg, dict) else None


def _first(*values):
    return next((v for v in values if v is not None), None)


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _mmsi(value) -> int | None:
    try:
        mmsi = int(value)
    except (TypeError, ValueError):
        return None
    return mmsi if mmsi > 0 else None


def _valid_position(lat, lon) -> bool:
    lat, lon = _number(lat), _number(lon)
    return lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180


def _below(value, unavailable):
    value = _number(value)
    if value is None or value < 0 or value >= unavailable:
        return None
    return value


def _heading(value):
    value = _number(value)
    if value is None or not 0 <= value < 360:  # 511 = not available
        return None
    return value


def _clean_name(value) -> str | None:
    if not isinstance(value, str):
        return None
    # AIS 6-bit text pads with '@'; aisstream also pads with spaces.
    return value.replace("@", " ").strip() or None


def _set_static(fields: dict, name, ship_type) -> None:
    name = _clean_name(name)
    if name:
        fields["name"] = name
    ship_type = _number(ship_type)
    if ship_type:
        fields["ship_type"] = int(ship_type)
