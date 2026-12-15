"""Writes small Garmin FIT dive files for tests: invented dives, with no one's data in them.

The message and field numbers are the ones a Descent Mk2's own files use (Garmin's FIT
profile). Real files are not committed (ADR 0064); ``test_import_garmin_real.py`` reads a
local folder of them.
"""

from __future__ import annotations

import io
import struct
import zipfile
from datetime import UTC, datetime

FIT_EPOCH = 631065600  # 1989-12-31T00:00:00Z
ENUM, SINT8, UINT8, UINT16, SINT32, UINT32, UINT32Z = 0x00, 0x01, 0x02, 0x84, 0x85, 0x86, 0x8C
PACK = {ENUM: "B", SINT8: "b", UINT8: "B", UINT16: "H", SINT32: "i", UINT32: "I", UINT32Z: "I"}

DESCENT_MK2 = 3258
DIVING, RUNNING = 53, 1  # sport
SINGLE_GAS = 53  # sub_sport
SERIAL = 1234567890
START = datetime(2026, 3, 4, 15, 30, 0, tzinfo=UTC)  # 10:30 at UTC-5
UTC_OFFSET_S = -5 * 3600


def fit_time(when: datetime) -> int:
    return int(when.timestamp()) - FIT_EPOCH


def semicircles(degrees: float) -> int:
    return round(degrees * 2**31 / 180)


def crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def message(number: int, *values: tuple[int, int, int], order: str = "<") -> bytes:
    """A definition and one data message; ``values`` are (field number, base type, value)."""
    fields = b"".join(bytes((n, struct.calcsize(PACK[t]), t)) for n, t, _ in values)
    big = order == ">"
    head = bytes((0x40, 0, int(big))) + struct.pack(order + "H", number) + bytes((len(values),))
    data = b"".join(struct.pack(order + PACK[t], v) for _, t, v in values)
    return head + fields + b"\x00" + data


def fit(body: bytes) -> bytes:
    head = struct.pack("<BBHI4s", 14, 0x10, 2132, len(body), b".FIT")
    head += struct.pack("<H", crc16(head))
    return head + body + struct.pack("<H", crc16(head + body))


def profile() -> list[tuple[int, float, int, int]]:
    """(seconds, metres, Celsius, no-deco seconds) for a 10-minute dive to 18 m."""
    rows = []
    for t in range(0, 601, 10):
        depth = min(18.0, t * 0.15) if t < 420 else max(0.0, 18.0 - (t - 420) * 0.1)
        rows.append((t, depth, 24 if depth > 10 else 27, 3000 - t))
    return rows


def dive(
    *,
    start: datetime = START,
    serial: int = SERIAL,
    product: int = DESCENT_MK2,
    manufacturer: int = 1,
    sport: int = DIVING,
    sub_sport: int = SINGLE_GAS,
    number: int | None = 12,
    oxygen: int = 32,
    entry: tuple[float, float] | None = None,
    exit: tuple[float, float] | None = None,
    order: str = "<",
) -> bytes:
    t0 = fit_time(start)
    end = t0 + 600

    def msg(number, *values):
        return message(number, *values, order=order)

    parts = [
        msg(
            0,  # file_id
            *((3, UINT32Z, serial), (4, UINT32, end + 60), (1, UINT16, manufacturer)),
            *((2, UINT16, product), (0, ENUM, 4)),
        ),
        msg(2, (1, UINT32, 0), (2, UINT32, UTC_OFFSET_S & 0xFFFFFFFF)),  # device_settings
        msg(12, (0, ENUM, sport), (1, ENUM, sub_sport)),  # sport
        msg(259, (254, UINT16, 0), (0, UINT8, 0), (1, UINT8, oxygen), (2, ENUM, 1)),  # dive_gas
    ]
    for t, depth, temp, ndl in profile():
        parts.append(
            msg(
                20,  # record
                *((253, UINT32, t0 + t), (92, UINT32, round(depth * 1000)), (93, UINT32, 0)),
                *((94, UINT32, 0), (95, UINT32, 0), (96, UINT32, ndl)),
                *((13, SINT8, temp), (97, UINT8, t // 100)),
            )
        )
    # A moment with an event and nothing measured, as the watch writes at the end of a dive.
    parts.append(msg(21, (253, UINT32, end + 5), (0, ENUM, 0), (1, ENUM, 4)))
    summary = [(0, UINT16, 18), (1, UINT16, 0), (2, UINT32, 13500), (3, UINT32, 18000)]
    summary += [(11, UINT32, 590_000)]
    if number is not None:
        summary.append((10, UINT32, number))
    parts.append(msg(268, *summary))
    session = [(253, UINT32, end), (2, UINT32, t0), (5, ENUM, sport), (6, ENUM, sub_sport)]
    for place, (lat, lon) in ((entry, (3, 4)), (exit, (38, 39))):
        if place is not None:
            session += [(lat, SINT32, semicircles(place[0])), (lon, SINT32, semicircles(place[1]))]
    parts.append(msg(18, *session))
    parts.append(msg(34, (253, UINT32, end), (5, UINT32, end + UTC_OFFSET_S)))  # activity
    return fit(b"".join(parts))


def zipped(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()
