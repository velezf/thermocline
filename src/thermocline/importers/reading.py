"""Reading a Shearwater Cloud export: everything that touches the uploaded file's bytes.

This is the untrusted half of an import. SQLite opens the file, zlib inflates each log
and libdivecomputer (C) parses it, all inside the import worker (``worker.py``, ADR 0059).
The import service (``service.py``) gets back plain values, an ``ExportReading``, and
writes them; it never opens the file itself.

A dive whose fingerprint is in ``known`` (already in the importer's log) is identified but
never parsed (ADR 0005), and libdivecomputer is only needed once a dive needs parsing.

The reading crosses from the worker as JSON (``reading_to_json``). ``reading_from_json``
checks every field on the way back, since a worker that a crafted file took over could
answer anything.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Callable, Iterable
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Literal, Protocol

from .. import libdc
from .shearwater import MAX_LOG_SIZE, CorruptLog, decompress_log, log_identity, read_cloud_bytes

SUPPORTED_FORMAT = "sw-pnf"
# Shearwater model numbers live in two libdivecomputer families; Subsurface tries both,
# then falls back to the Petrel parser for a model this libdivecomputer doesn't know.
FAMILIES = (libdc.DC_FAMILY_SHEARWATER_PETREL, libdc.DC_FAMILY_SHEARWATER_PREDATOR)
FALLBACK_MODEL = 3  # Petrel

Outcome = Literal["deleted", "skipped", "known", "new"]
OUTCOMES = frozenset(("deleted", "skipped", "known", "new"))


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
    path = Path(path)
    return read_export_bytes(path.read_bytes(), path.name, known, load_libdc)


def read_export_bytes(
    data: bytes, name: str, known: Iterable[str], load_libdc: Callable[[], libdc.LibDC]
) -> ExportReading:
    """Read every dive of an export held in memory; ``name`` is only used in messages."""
    export = read_cloud_bytes(data, name)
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


# --- across the process boundary ---------------------------------------------------------

TEXT_FIELDS = ("source_id", "location", "site", "buddy", "notes", "reason", "fingerprint", "serial")
SAMPLE_FIELDS = tuple(f.name for f in fields(libdc.Sample))  # t_s first
SAMPLE_INTEGERS = frozenset(("ndl_s", "tts_s"))  # t_s is an integer too, and never None
PARSED_TEXT = ("vendor", "product")
PARSED_OPTIONAL_TEXT = ("start_local", "dive_mode")
PARSED_INTEGERS = ("duration_s",)
PARSED_NUMBERS = (
    "max_depth_m",
    "avg_depth_m",
    "min_temp_c",
    "max_temp_c",
    "surface_pressure_bar",
)
GAS_KEYS = frozenset(("o2", "he", "diluent"))
MAX_DIVES = 200_000
MAX_SAMPLES = 2_000_000
MAX_TEXT = 1_000_000  # characters, per field


class BadReading(ValueError):
    """A worker's answer that doesn't have the shape of an ``ExportReading``."""


def reading_to_json(reading: ExportReading) -> dict:
    return {"dives": [_dive_to_json(d) for d in reading.dives]}


def _dive_to_json(dive: DiveReading) -> dict:
    out: dict = {name: getattr(dive, name) for name in TEXT_FIELDS}
    out["dive_number"] = dive.dive_number
    out["outcome"] = dive.outcome
    out["log"] = base64.b64encode(dive.log).decode("ascii")
    p = dive.parsed
    if p is None:
        out["parsed"] = None
        return out
    out["parsed"] = {
        **{name: getattr(p, name) for name in PARSED_TEXT + PARSED_OPTIONAL_TEXT},
        **{name: getattr(p, name) for name in PARSED_INTEGERS + PARSED_NUMBERS},
        "gases": p.gases,
        "samples": [[getattr(s, name) for name in SAMPLE_FIELDS] for s in p.samples],
    }
    return out


def reading_from_json(obj) -> ExportReading:
    """The ``ExportReading`` a worker sent, every field checked; ``BadReading`` if not."""
    obj = _dict(obj, "reading")
    dives = _list(obj.get("dives"), "dives", MAX_DIVES)
    return ExportReading(dives=[_dive_from_json(d) for d in dives])


def _dive_from_json(obj) -> DiveReading:
    obj = _dict(obj, "dive")
    text = {name: _text(obj.get(name), name) for name in TEXT_FIELDS}
    outcome = obj.get("outcome")
    if outcome not in OUTCOMES:
        raise BadReading(f"unknown outcome {outcome!r}")
    raw = _text(obj.get("log"), "log", limit=(MAX_LOG_SIZE + 2) // 3 * 4)
    try:
        log = base64.b64decode(raw, validate=True)
    except binascii.Error as exc:
        raise BadReading(f"log is not base64 ({exc})") from exc
    parsed = None if obj.get("parsed") is None else _parsed_from_json(obj["parsed"])
    if (outcome == "new") != (parsed is not None):
        raise BadReading("a new dive, and only a new dive, carries its parsed log")
    if outcome in ("new", "known") and not text["fingerprint"]:
        raise BadReading(f"a {outcome} dive without a fingerprint")
    return DiveReading(
        dive_number=_optional(_int, obj.get("dive_number"), "dive_number"),
        outcome=outcome,
        log=log,
        parsed=parsed,
        **text,
    )


def _parsed_from_json(obj) -> libdc.ParsedDive:
    obj = _dict(obj, "parsed")
    values: dict = {name: _text(obj.get(name), name) for name in PARSED_TEXT}
    values |= {name: _optional(_text, obj.get(name), name) for name in PARSED_OPTIONAL_TEXT}
    values |= {name: _optional(_int, obj.get(name), name) for name in PARSED_INTEGERS}
    values |= {name: _optional(_number, obj.get(name), name) for name in PARSED_NUMBERS}
    gases = [_gas(g) for g in _list(obj.get("gases"), "gases", 100)]
    samples = [_sample(s) for s in _list(obj.get("samples"), "samples", MAX_SAMPLES)]
    return libdc.ParsedDive(gases=gases, samples=samples, **values)


def _gas(obj) -> dict:
    gas = _dict(obj, "gas")
    if not set(gas) <= GAS_KEYS or "o2" not in gas or "he" not in gas:
        raise BadReading(f"a gas with keys {sorted(gas)}")
    _number(gas["o2"], "o2")
    _number(gas["he"], "he")
    if "diluent" in gas and gas["diluent"] is not True:
        raise BadReading("diluent is only ever true")
    return gas


def _sample(obj) -> libdc.Sample:
    row = _list(obj, "sample", len(SAMPLE_FIELDS))
    if len(row) != len(SAMPLE_FIELDS):
        raise BadReading(f"a sample with {len(row)} values")
    values = {}
    for name, value in zip(SAMPLE_FIELDS, row, strict=True):
        if name == "t_s":
            values[name] = _int(value, name)
        elif name in SAMPLE_INTEGERS:
            values[name] = _optional(_int, value, name)
        else:
            values[name] = _optional(_number, value, name)
    return libdc.Sample(**values)


def _dict(value, what: str) -> dict:
    if type(value) is not dict:
        raise BadReading(f"{what} is not an object")
    return value


def _list(value, what: str, limit: int) -> list:
    if type(value) is not list or len(value) > limit:
        raise BadReading(f"{what} is not a list of at most {limit}")
    return value


def _text(value, what: str, limit: int = MAX_TEXT) -> str:
    if type(value) is not str or len(value) > limit:
        raise BadReading(f"{what} is not text")
    return value


def _int(value, what: str) -> int:
    if type(value) is not int:
        raise BadReading(f"{what} is not an integer")
    return value


def _number(value, what: str) -> float | int:
    if type(value) not in (int, float):
        raise BadReading(f"{what} is not a number")
    return value


def _optional(check, value, what: str):
    return None if value is None else check(value, what)
