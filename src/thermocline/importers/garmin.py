"""Reading what identifies a Garmin dive in its ``.fit`` file (no libdivecomputer here).

A Descent watch records each dive as one FIT activity; Garmin Connect's "Export File" gives
that file back, in a ``.zip``. libdivecomputer reads the profile (``reading.py``). This module
reads the few values around it: whose dive it is (serial number and start time), whether it is
a dive at all, its number, and where the watch had a GPS fix.

The format is Garmin's FIT protocol: a header, then definition messages that describe the
fields of the data messages after them, then a CRC. Message and field numbers are from Garmin's
FIT profile. The file is untrusted: every length is checked before it is used.
"""

from __future__ import annotations

import io
import struct
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass

from .shearwater import MAX_LOG_SIZE, CorruptLog

FIT_MAGIC = b".FIT"  # at offset 8
ZIP_MAGIC = b"PK\x03\x04"
MAX_FILES = 1000  # .fit files read from one .zip
GARMIN = 1  # file_id.manufacturer

FILE_ID, SESSION, DIVE_SUMMARY = 0, 18, 268
WANTED = {
    FILE_ID: {1: "manufacturer", 2: "product", 3: "serial"},
    SESSION: {
        2: "start_time",
        5: "sport",
        6: "sub_sport",
        3: "entry_lat",
        4: "entry_lon",
        38: "exit_lat",
        39: "exit_lon",
    },
    DIVE_SUMMARY: {10: "dive_number"},
}
SPORT_DIVING = 53
# single gas, multi gas, gauge, apnea, apnea hunt, CCR: as libdivecomputer's garmin_parser.c
DIVE_SUB_SPORTS = frozenset((53, 54, 55, 56, 57, 63))

# Base type -> (size, signed, the value that means "not set"). Other types aren't needed.
INTEGERS = {
    0x00: (1, False, 0xFF),  # enum
    0x02: (1, False, 0xFF),  # uint8
    0x84: (2, False, 0xFFFF),  # uint16
    0x85: (4, True, 0x7FFFFFFF),  # sint32
    0x86: (4, False, 0xFFFFFFFF),  # uint32
    0x8C: (4, False, 0),  # uint32z
}


class NotADive(Exception):
    """A FIT file that isn't a Garmin dive; ``str()`` completes "<file> ..."."""


@dataclass(frozen=True)
class GarminDive:
    serial: str  # decimal, as the watch shows it
    product: int  # FIT product number, libdivecomputer's model
    start_time: int  # seconds in FIT time, UTC
    dive_number: int | None
    gps: tuple[float, float] | None  # where the dive started, else where it ended

    @property
    def fingerprint(self) -> str:
        """``dive.fingerprint``: ``<serial>:<start time hex>``."""
        return f"{self.serial}:{self.start_time:08x}"


def is_fit(data: bytes) -> bool:
    return data[8:12] == FIT_MAGIC


def is_zip(data: bytes) -> bool:
    return data[:4] == ZIP_MAGIC


def identify(data: bytes) -> GarminDive:
    """What the file says about its dive. ``CorruptLog`` or ``NotADive`` when it can't be used."""
    found: dict[str, int] = {}
    session: dict[str, int] | None = None
    for number, values in _messages(data):
        if number == SESSION:
            if session is None and _is_dive(values):
                session = values
        else:
            found |= values
    if session is None:
        raise NotADive("is a Garmin activity, but not a dive")
    if found.get("manufacturer") != GARMIN:
        raise NotADive("was not made by a Garmin watch, so it can't be read yet")
    if "serial" not in found:
        raise NotADive("has no serial number, so its dive can't be told from others")
    if "start_time" not in session:
        raise NotADive("has no start time")
    return GarminDive(
        serial=str(found["serial"]),
        product=found.get("product", 0),
        start_time=session["start_time"],
        dive_number=found.get("dive_number"),
        gps=_position(session, "entry") or _position(session, "exit"),
    )


def _is_dive(session: dict[str, int]) -> bool:
    return session.get("sport") == SPORT_DIVING or session.get("sub_sport") in DIVE_SUB_SPORTS


def _position(session: dict[str, int], which: str) -> tuple[float, float] | None:
    lat, lon = session.get(f"{which}_lat"), session.get(f"{which}_lon")
    if lat is None or lon is None or (lat == 0 and lon == 0):
        return None
    degrees = (lat * 180 / 2**31, lon * 180 / 2**31)
    return degrees if abs(degrees[0]) <= 90 else None


def _messages(data: bytes) -> Iterator[tuple[int, dict[str, int]]]:
    """Each wanted message as (number, its set values by name)."""
    body = _checked_body(data)
    # local type -> (message number, byte order, size, [(name, offset, size, signed, unset)])
    defined: dict[int, tuple[int, str, int, list]] = {}
    at, end = 0, len(body)
    try:
        while at < end:
            head = body[at]
            at += 1
            if head & 0x40 and not head & 0x80:
                at = _define(body, at, head, defined)
                continue
            local = (head >> 5) & 3 if head & 0x80 else head & 0x0F
            number, order, size, wanted = defined[local]
            if at + size > end:
                raise CorruptLog("a message runs past the end of the file")
            if wanted:
                values = {}
                for name, offset, length, signed, unset in wanted:
                    start = at + offset
                    value = int.from_bytes(body[start : start + length], order, signed=signed)
                    if value != unset:
                        values[name] = value
                yield number, values
            at += size
    except (KeyError, IndexError, struct.error) as exc:
        raise CorruptLog("its messages don't make sense") from exc


def _define(body: bytes, at: int, head: int, defined: dict) -> int:
    """Take in the definition message at ``at``; returns where the next message starts."""
    order = "big" if body[at + 1] else "little"
    number = int.from_bytes(body[at + 2 : at + 4], order)
    count = body[at + 4]
    at += 5
    names, wanted, size = WANTED.get(number, {}), [], 0
    for _ in range(count):
        field, length, base = body[at], body[at + 1], body[at + 2]
        integer = INTEGERS.get(base)
        if field in names and integer is not None and integer[0] == length:
            wanted.append((names[field], size, *integer))
        size += length
        at += 3
    if head & 0x20:  # developer fields: sizes only, after the ordinary ones
        for i in range(body[at]):
            size += body[at + 1 + 3 * i + 1]
        at += 1 + 3 * body[at]
    defined[head & 0x0F] = (number, order, size, wanted)
    return at


def _checked_body(data: bytes) -> bytes:
    if len(data) > MAX_LOG_SIZE:
        raise CorruptLog("is too large to be a dive")
    if len(data) < 14 or not is_fit(data) or data[0] < 12:
        raise CorruptLog("is not a FIT file")
    header, (size,) = data[0], struct.unpack_from("<I", data, 4)
    end = header + size
    if end + 2 > len(data):
        raise CorruptLog("is incomplete; download it again")
    if _crc(data[:end]) != int.from_bytes(data[end : end + 2], "little"):
        raise CorruptLog("is damaged (its checksum is wrong); download it again")
    return data[header:end]


def _crc_table() -> tuple[int, ...]:
    table = []
    for byte in range(256):
        crc = byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
        table.append(crc)
    return tuple(table)


CRC_TABLE = _crc_table()


def _crc(data: bytes) -> int:
    crc, table = 0, CRC_TABLE
    for byte in data:
        crc = (crc >> 8) ^ table[(crc ^ byte) & 0xFF]
    return crc


def files_in_zip(data: bytes) -> Iterator[tuple[str, bytes | CorruptLog]]:
    """Each ``.fit`` file in a ``.zip`` held in memory: its name, and its bytes or what's wrong.

    ``CorruptLog`` when the ``.zip`` itself can't be read. No more than ``MAX_LOG_SIZE`` of any
    file is ever inflated, whatever size the ``.zip`` claims.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError, struct.error, NotImplementedError) as exc:
        raise CorruptLog("is not a .zip file that can be read") from exc
    entries = [e for e in archive.infolist() if _is_dive_file(e.filename)]
    if len(entries) > MAX_FILES:
        raise CorruptLog(f"has {len(entries)} .fit files; import at most {MAX_FILES} at a time")
    for entry in entries:
        name = entry.filename.rsplit("/", 1)[-1]
        if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            yield name, CorruptLog("can't be unpacked (an unusual compression)")
            continue
        try:
            with archive.open(entry) as f:
                content = f.read(MAX_LOG_SIZE + 1)
        except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, OSError) as exc:
            yield name, CorruptLog(f"can't be unpacked ({exc})")
            continue
        yield name, content


def _is_dive_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return name.lower().endswith(".fit") and not name.startswith("._")
