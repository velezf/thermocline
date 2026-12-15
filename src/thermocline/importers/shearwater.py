"""Reading a Shearwater Cloud "export whole database" SQLite file (no libdivecomputer here).

Layout (see docs/adr/0001): ``dive_details`` holds per-dive metadata keyed by ``DiveId``;
``log_data`` (joined on ``log_id``) holds the computer log in ``data_bytes_1`` as a
little-endian uint32 length followed by a gzip stream; ``DeletedLogs`` lists dives the
user deleted in Shearwater Cloud. Constants follow Subsurface's
``core/import-shearwater.cpp`` (``shearwater_cloud_log_data``).
"""

from __future__ import annotations

import sqlite3
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

from .errors import NotAnExport

MAX_LOG_SIZE = 16 * 1024 * 1024
RECORD_SIZE = 32
FINAL_RECORD = 0xFF
FINAL_SERIAL_OFFSET = 2
FINAL_MODEL_OFFSET = 13
FINGERPRINT_OFFSET = 12
FINGERPRINT_SIZE = 4

REQUIRED_TABLES = ("dive_details", "log_data")


class NotShearwaterCloudDB(NotAnExport):
    """The file is not a Shearwater Cloud database export."""


class CorruptLog(Exception):
    """A dive's stored log cannot be decoded."""


@dataclass(frozen=True)
class LogIdentity:
    serial: str  # 8 lowercase hex digits, as Subsurface formats it
    fingerprint_hex: str  # the 4 bytes libdivecomputer uses as the dive fingerprint
    model: int  # Shearwater model number (libdivecomputer descriptor model)

    @property
    def fingerprint(self) -> str:
        """``dive.fingerprint``: ``<serial>:<fingerprint hex>``."""
        return f"{self.serial}:{self.fingerprint_hex}"


@dataclass(frozen=True)
class CloudDive:
    source_id: str  # dive_details.DiveId
    dive_number: int | None
    location: str
    site: str
    buddy: str
    notes: str
    format: str  # log_data.format, 'sw-pnf' for every current export
    blob: bytes  # log_data.data_bytes_1, still compressed


@dataclass(frozen=True)
class CloudExport:
    dives: list[CloudDive]
    deleted: set[str]


def decompress_log(blob: bytes) -> bytes:
    """``data_bytes_1`` -> the raw computer log, the bytes a Bluetooth download returns."""
    if not blob or len(blob) < 4:
        raise CorruptLog("log blob is empty or too short")
    (length,) = struct.unpack("<I", blob[:4])
    if length == 0 or length > MAX_LOG_SIZE:
        raise CorruptLog(f"implausible log length {length}")
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)  # gzip header, not zlib
    try:
        log = inflater.decompress(blob[4:], length + 1)
    except zlib.error as exc:
        raise CorruptLog(f"log is not a valid gzip stream ({exc})") from exc
    if not inflater.eof:
        raise CorruptLog("gzip stream is truncated")
    if len(log) != length:
        raise CorruptLog(f"log is {len(log)} bytes, header says {length}")
    return log


def final_record_offset(log: bytes) -> int | None:
    """Offset of the last 32-byte record that starts with 0xFF (serial and model live there)."""
    for offset in range(len(log) // RECORD_SIZE * RECORD_SIZE - RECORD_SIZE, -1, -RECORD_SIZE):
        if log[offset] == FINAL_RECORD:
            return offset
    return None


def log_identity(log: bytes) -> LogIdentity:
    if len(log) < FINGERPRINT_OFFSET + FINGERPRINT_SIZE:
        raise CorruptLog(f"log is only {len(log)} bytes")
    final = final_record_offset(log)
    if final is None or final + FINAL_MODEL_OFFSET >= len(log):
        raise CorruptLog("log has no final record (serial number unknown)")
    serial = int.from_bytes(
        log[final + FINAL_SERIAL_OFFSET : final + FINAL_SERIAL_OFFSET + 4], "big"
    )
    fingerprint = log[FINGERPRINT_OFFSET : FINGERPRINT_OFFSET + FINGERPRINT_SIZE]
    return LogIdentity(
        serial=f"{serial:08x}",
        fingerprint_hex=fingerprint.hex(),
        model=log[final + FINAL_MODEL_OFFSET],
    )


def _int_or_none(value) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


SQLITE_MAGIC = b"SQLite format 3\x00"
JOURNAL_MODE_BYTES = slice(18, 20)  # file format write and read versions: 1 rollback, 2 WAL


def read_cloud_db(path: str | Path) -> CloudExport:
    """Read every dive with a stored log from the export at ``path``; never writes to it."""
    path = Path(path)
    return read_cloud_bytes(path.read_bytes(), path.name)


def read_cloud_bytes(data: bytes, name: str) -> CloudExport:
    """Read every dive with a stored log from an export's bytes, in memory (ADR 0059).

    No file is opened: the import worker reads its export after it has lost the right to
    open files. ``name`` is only used in messages. The file is untrusted, so SQLite runs
    defensively: no schema-defined functions, no writes, temporary data in memory.
    """
    if data[:16] == SQLITE_MAGIC and data[JOURNAL_MODE_BYTES] == b"\x02\x02":
        # Saved in WAL mode. An in-memory database can't use WAL, and an upload carries no
        # -wal file beside it, so read it as the rollback-journal database it then is.
        data = data[:18] + b"\x01\x01" + data[20:]
    db = sqlite3.connect(":memory:")
    try:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
        db.execute("PRAGMA trusted_schema = OFF")
        try:
            db.deserialize(data)
            db.execute("PRAGMA query_only = ON")
            db.execute("PRAGMA temp_store = MEMORY")
        except (sqlite3.Error, OverflowError) as exc:
            raise NotShearwaterCloudDB(f"{name} cannot be opened: {exc}") from exc
        try:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        except sqlite3.DatabaseError as exc:
            raise NotShearwaterCloudDB(
                f"{name} is not a Shearwater Cloud database export (not SQLite: {exc})"
            ) from exc
        missing = [t for t in REQUIRED_TABLES if t not in tables]
        if missing:
            raise NotShearwaterCloudDB(
                f"{name} is not a Shearwater Cloud database export (no {', '.join(missing)} table)"
            )
        try:
            rows = db.execute(
                "SELECT d.DiveId, d.DiveNumber, d.Location, d.Site, d.Buddy, d.Notes,"
                " l.format, l.data_bytes_1"
                " FROM dive_details AS d JOIN log_data AS l ON d.DiveId = l.log_id"
            ).fetchall()
            deleted: set[str] = set()
            if "DeletedLogs" in tables:
                deleted = {str(r[0]) for r in db.execute("SELECT DiveID FROM DeletedLogs")}
        except sqlite3.DatabaseError as exc:
            raise NotShearwaterCloudDB(
                f"{name} is not a Shearwater Cloud database export ({exc})"
            ) from exc
    finally:
        db.close()

    dives = [
        CloudDive(
            source_id=str(dive_id),
            dive_number=_int_or_none(number),
            location=(location or "").strip(),
            site=(site or "").strip(),
            buddy=(buddy or "").strip(),
            notes=notes or "",
            format=fmt or "",
            blob=bytes(blob) if blob is not None else b"",
        )
        for dive_id, number, location, site, buddy, notes, fmt, blob in rows
    ]
    return CloudExport(dives=dives, deleted=deleted)
