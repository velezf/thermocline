"""Reading a Shearwater Cloud export: everything that touches the uploaded file's bytes.

This is the untrusted half of an import. SQLite opens the file, zlib inflates each log
and libdivecomputer (C) parses it. The import service (``service.py``) gets back plain
values, an ``ExportReading``, and writes them; it never opens the file itself.

A dive whose fingerprint is in ``known`` (already in the importer's log) is identified but
never parsed (ADR 0005), and libdivecomputer is only loaded once a dive needs parsing.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from .. import libdc
from .shearwater import CorruptLog, decompress_log, log_identity, read_cloud_db

SUPPORTED_FORMAT = "sw-pnf"
# Shearwater model numbers live in two libdivecomputer families; Subsurface tries both,
# then falls back to the Petrel parser for a model this libdivecomputer doesn't know.
FAMILIES = (libdc.DC_FAMILY_SHEARWATER_PETREL, libdc.DC_FAMILY_SHEARWATER_PREDATOR)
FALLBACK_MODEL = 3  # Petrel

Outcome = Literal["deleted", "skipped", "known", "new"]


@dataclass(frozen=True)
class DiveReading:
    """One dive of the export, and what reading it found."""

    source_id: str  # dive_details.DiveId
    dive_number: int | None
    outcome: Outcome
    location: str = ""
    site: str = ""
    buddy: str = ""  # new dives only
    notes: str = ""  # new dives only
    reason: str = ""  # why a skipped dive was skipped
    fingerprint: str = ""  # known and new dives
    serial: str = ""  # new dives
    log: bytes = b""  # new dives: the raw computer log
    parsed: libdc.ParsedDive | None = None  # new dives


@dataclass(frozen=True)
class ExportReading:
    dives: list[DiveReading]


class Reader(Protocol):
    """Reads the export at ``path``, given the fingerprints already in the importer's log.

    Raises ``NotShearwaterCloudDB`` when the file isn't an export, and
    ``libdc.LibDCUnavailable`` when a dive needs parsing and the library can't be loaded.
    """

    def __call__(self, path: Path, known: frozenset[str]) -> ExportReading: ...


def _parse(lib: libdc.LibDC, log: bytes, model: int) -> libdc.ParsedDive:
    for family in FAMILIES:
        if lib.descriptor(family, model) is not None:
            return lib.parse(log, family, model)
    parsed = lib.parse(log, libdc.DC_FAMILY_SHEARWATER_PETREL, FALLBACK_MODEL)
    parsed.product = f"unknown model {model}"
    return parsed


def read_export(
    path: str | Path, known: Iterable[str], load_libdc: Callable[[], libdc.LibDC]
) -> ExportReading:
    """Read every dive of the export at ``path`` (see the module docstring)."""
    export = read_cloud_db(path)
    known = set(known)
    lib: libdc.LibDC | None = None
    dives: list[DiveReading] = []

    for dive in export.dives:
        found = {
            "source_id": dive.source_id,
            "dive_number": dive.dive_number,
            "location": dive.location,
            "site": dive.site,
        }

        def skipped(reason: str, found=found) -> None:
            dives.append(DiveReading(outcome="skipped", reason=reason, **found))

        if dive.source_id in export.deleted:
            dives.append(DiveReading(outcome="deleted", **found))
            continue
        if dive.format != SUPPORTED_FORMAT:
            skipped(f"unsupported log format {dive.format!r}")
            continue
        try:
            log = decompress_log(dive.blob)
            ident = log_identity(log)
        except CorruptLog as exc:
            skipped(f"corrupt log: {exc}")
            continue
        if ident.fingerprint in known:
            dives.append(DiveReading(outcome="known", fingerprint=ident.fingerprint, **found))
            continue

        if lib is None:
            lib = load_libdc()  # LibDCUnavailable propagates
        try:
            parsed = _parse(lib, log, ident.model)
        except libdc.LibDCUnavailable:
            raise
        except libdc.LibDCError as exc:
            skipped(f"libdivecomputer could not parse the log: {exc}")
            continue
        if not parsed.start_local:
            skipped("log has no start time")
            continue

        known.add(ident.fingerprint)  # the same log twice in one file is added once
        dives.append(
            DiveReading(
                outcome="new",
                buddy=dive.buddy,
                notes=dive.notes,
                fingerprint=ident.fingerprint,
                serial=ident.serial,
                log=log,
                parsed=parsed,
                **found,
            )
        )
    return ExportReading(dives=dives)


@dataclass(frozen=True)
class InProcessReader:
    """Reads the export inside this process."""

    load_libdc: Callable[[], libdc.LibDC]

    def __call__(self, path: Path, known: frozenset[str]) -> ExportReading:
        return read_export(path, known, self.load_libdc)
