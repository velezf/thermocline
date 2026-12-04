"""The Shearwater Cloud import, shared by the CLI command and the upload route.

One call imports one export file in one transaction. A dive whose identity
(``<serial>:<fingerprint>``) is already in the database is never re-parsed and its
logbook fields are never touched; the only thing a newer export can add to it is
``source_location``/``source_site`` text that was missing before.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .. import libdc
from .shearwater import CorruptLog, decompress_log, log_identity, read_cloud_db

IMPORTER = "shearwater-cloud-db"
RAW_FORMAT = "shearwater-sw-pnf"
SUPPORTED_FORMAT = "sw-pnf"
# Shearwater model numbers live in two libdivecomputer families; Subsurface tries both,
# then falls back to the Petrel parser for a model this libdivecomputer doesn't know.
FAMILIES = (libdc.DC_FAMILY_SHEARWATER_PETREL, libdc.DC_FAMILY_SHEARWATER_PREDATOR)
FALLBACK_MODEL = 3  # Petrel


@dataclass(frozen=True)
class Skipped:
    dive_number: int | None
    source_id: str
    reason: str

    def __str__(self) -> str:
        number = f"dive {self.dive_number}" if self.dive_number is not None else "a dive"
        return f"{number} (Shearwater id {self.source_id}): {self.reason}"


@dataclass
class ImportResult:
    import_source_id: int | None = None
    seen: int = 0  # dives in the file that were not deleted in Shearwater Cloud
    added: int = 0
    already: int = 0
    deleted: int = 0
    skipped: list[Skipped] = field(default_factory=list)
    new_dive_ids: list[int] = field(default_factory=list)
    new_without_site: int = 0

    @property
    def needs_site(self) -> bool:
        """True when any newly added dive has no site yet (the route then goes to /inbox)."""
        return self.new_without_site > 0

    def summary(self) -> str:
        return f"added {self.added}, already had {self.already}"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse(lib: libdc.LibDC, log: bytes, model: int) -> libdc.ParsedDive:
    for family in FAMILIES:
        if lib.descriptor(family, model) is not None:
            return lib.parse(log, family, model)
    parsed = lib.parse(log, libdc.DC_FAMILY_SHEARWATER_PETREL, FALLBACK_MODEL)
    parsed.product = f"unknown model {model}"
    return parsed


def import_shearwater_cloud(
    conn: sqlite3.Connection,
    path: str | Path,
    *,
    owner: int,
    filename: str | None = None,
    load_libdc: Callable[[], libdc.LibDC],
) -> ImportResult:
    """Import every dive of a Shearwater Cloud export into ``owner``'s log in ``conn``.

    A dive already in that log (same fingerprint) is not added again (ADR 0005); the same
    export imported by someone else becomes their own dives (ADR 0055).

    Raises ``NotShearwaterCloudDB`` before touching the database if the file isn't an
    export, and ``libdc.LibDCUnavailable`` (after rolling back) if a new dive needs
    parsing and the library can't be loaded. Per-dive problems end up in
    ``result.skipped``.
    """
    path = Path(path)
    export = read_cloud_db(path)
    result = ImportResult()
    lib: libdc.LibDC | None = None

    try:
        cur = conn.execute(
            "INSERT INTO import_source (user_id, sha256, filename, importer) VALUES (?, ?, ?, ?)",
            (owner, _sha256(path), filename or path.name, IMPORTER),
        )
        result.import_source_id = cur.lastrowid

        for dive in export.dives:
            if dive.source_id in export.deleted:
                result.deleted += 1
                continue
            result.seen += 1

            def skip(reason: str, dive=dive) -> None:
                result.skipped.append(Skipped(dive.dive_number, dive.source_id, reason))

            if dive.format != SUPPORTED_FORMAT:
                skip(f"unsupported log format {dive.format!r}")
                continue
            try:
                log = decompress_log(dive.blob)
                ident = log_identity(log)
            except CorruptLog as exc:
                skip(f"corrupt log: {exc}")
                continue

            existing = conn.execute(
                "SELECT id FROM dive WHERE user_id = ? AND fingerprint = ?",
                (owner, ident.fingerprint),
            ).fetchone()
            if existing is not None:
                result.already += 1
                _fill_missing_source_text(conn, owner, existing[0], dive.location, dive.site)
                continue

            if lib is None:
                lib = load_libdc()  # LibDCUnavailable propagates: nothing is committed
            try:
                parsed = _parse(lib, log, ident.model)
            except libdc.LibDCUnavailable:
                raise
            except libdc.LibDCError as exc:
                skip(f"libdivecomputer could not parse the log: {exc}")
                continue
            if not parsed.start_local:
                skip("log has no start time")
                continue

            dive_id = _insert_dive(conn, owner, dive, ident, parsed, log, result.import_source_id)
            result.added += 1
            result.new_dive_ids.append(dive_id)
            result.new_without_site += 1  # imported dives never carry a site_id

        conn.execute(
            "UPDATE import_source SET dives_added = ?, dives_seen = ? WHERE id = ? AND user_id = ?",
            (result.added, result.seen, result.import_source_id, owner),
        )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return result


def _fill_missing_source_text(conn, owner: int, dive_id: int, location: str, site: str) -> None:
    """A newer export may carry place text the older one lacked; it is only a hint."""
    if location:
        conn.execute(
            "UPDATE dive SET source_location = ? WHERE id = ? AND user_id = ? "
            "AND (source_location IS NULL OR source_location = '')",
            (location, dive_id, owner),
        )
    if site:
        conn.execute(
            "UPDATE dive SET source_site = ? WHERE id = ? AND user_id = ? "
            "AND (source_site IS NULL OR source_site = '')",
            (site, dive_id, owner),
        )


def _insert_dive(
    conn, owner: int, dive, ident, parsed: libdc.ParsedDive, log: bytes, source_id
) -> int:
    cur = conn.execute(
        """INSERT INTO dive (
            user_id, fingerprint, computer_vendor, computer_model, computer_serial, dive_number,
            start_local, duration_s, max_depth_m, avg_depth_m, min_temp_c, max_temp_c,
            surface_pressure_bar, dive_mode, gases_json, source_location, source_site,
            buddy, journal, import_source_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            owner,
            ident.fingerprint,
            parsed.vendor or "Shearwater",
            parsed.product or None,
            ident.serial,
            dive.dive_number,
            parsed.start_local,
            parsed.duration_s,
            parsed.max_depth_m,
            parsed.avg_depth_m,
            parsed.min_temp_c,
            parsed.max_temp_c,
            parsed.surface_pressure_bar,
            parsed.dive_mode,
            json.dumps(parsed.gases),
            dive.location or None,
            dive.site or None,
            dive.buddy,
            dive.notes,
            source_id,
        ),
    )
    dive_id = cur.lastrowid
    conn.executemany(
        """INSERT INTO sample (dive_id, user_id, t_s, depth_m, temp_c, pressure_bar, ppo2, cns,
                               ndl_s, deco_stop_m, tts_s)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (
                dive_id,
                owner,
                s.t_s,
                s.depth_m,
                s.temp_c,
                s.pressure_bar,
                s.ppo2,
                s.cns,
                s.ndl_s,
                s.deco_stop_m,
                s.tts_s,
            )
            for s in parsed.samples
        ],
    )
    conn.execute(
        "INSERT INTO raw_log (dive_id, user_id, format, data) VALUES (?, ?, ?, ?)",
        (dive_id, owner, RAW_FORMAT, log),
    )
    return dive_id
