"""Reading an uploaded file of dives: everything that touches the file's bytes.

The bytes say what the file is, never its name: a Shearwater Cloud export (SQLite), a Garmin
``.fit`` dive, or a ``.zip`` of those as Garmin Connect exports them (ADR 0064).

This is the untrusted half of an import. SQLite or zipfile opens the file, zlib inflates
each log and libdivecomputer (C) parses it, all inside the import worker (``worker.py``, ADR 0059).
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
from . import garmin
from .errors import NotAnExport
from .shearwater import (
    MAX_LOG_SIZE,
    SQLITE_MAGIC,
    CorruptLog,
    NotShearwaterCloudDB,
    decompress_log,
    log_identity,
    read_cloud_bytes,
)

# import_source.importer, by the kind of file read.
SHEARWATER = "shearwater-cloud-db"
GARMIN = "garmin-fit"
IMPORTERS = frozenset((SHEARWATER, GARMIN))

SUPPORTED_FORMAT = "sw-pnf"
# Shearwater model numbers live in two libdivecomputer families; Subsurface tries both,
# then falls back to the Petrel parser for a model this libdivecomputer doesn't know.
FAMILIES = (libdc.DC_FAMILY_SHEARWATER_PETREL, libdc.DC_FAMILY_SHEARWATER_PREDATOR)
FALLBACK_MODEL = 3  # Petrel
GARMIN_FILE_IMPORT = 0  # libdivecomputer's Garmin model for a FIT file from any watch

Outcome = Literal["deleted", "skipped", "known", "new"]
OUTCOMES = frozenset(("deleted", "skipped", "known", "new"))


@dataclass(frozen=True)
class DiveReading:
    """One dive of the file, and what reading it found."""

    source_id: str  # Shearwater: dive_details.DiveId; Garmin: the .fit file's name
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
    gps_lat: float | None = None  # new dives whose computer had a GPS fix
    gps_lon: float | None = None


@dataclass(frozen=True)
class ExportReading:
    dives: list[DiveReading]
    importer: str = SHEARWATER  # one of IMPORTERS


class Reader(Protocol):
    """Reads the export at ``path``, given the fingerprints already in the importer's log.

    ``name`` is the file's name for messages, when ``path`` has another. Raises
    ``NotAnExport`` when the file holds no dive that can be imported, and
    ``libdc.LibDCUnavailable`` when a dive needs parsing and the library can't be loaded.
    """

    def __call__(
        self, path: Path, known: frozenset[str], name: str | None = None
    ) -> ExportReading: ...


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
    """Read every dive of a file held in memory; ``name`` is only used in messages."""
    if garmin.is_fit(data):
        return _read_garmin_file(data, name, known, load_libdc)
    if garmin.is_zip(data):
        return _read_garmin_zip(data, name, known, load_libdc)
    if not data.startswith(SQLITE_MAGIC):
        raise NotShearwaterCloudDB(
            f"{name} is not a Shearwater Cloud database export, a Garmin .fit file or a .zip of "
            ".fit files"
        )
    return _read_shearwater(data, name, known, load_libdc)


def _read_shearwater(
    data: bytes, name: str, known: Iterable[str], load_libdc: Callable[[], libdc.LibDC]
) -> ExportReading:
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


# --- Garmin (ADR 0064) -------------------------------------------------------------------


def _read_garmin_file(data, name, known, load_libdc) -> ExportReading:
    dive = _read_garmin_dive(data, name, known, load_libdc)
    if dive.outcome == "skipped":
        raise NotAnExport(f"{name} {dive.reason}")
    return ExportReading(dives=[dive], importer=GARMIN)


def _read_garmin_zip(data, name, known, load_libdc) -> ExportReading:
    known = set(known)
    dives: list[DiveReading] = []
    try:
        for fit_name, content in garmin.files_in_zip(data):
            if isinstance(content, CorruptLog):
                dives.append(
                    DiveReading(fit_name, dive_number=None, outcome="skipped", reason=str(content))
                )
                continue
            dive = _read_garmin_dive(content, fit_name, known, load_libdc)
            if dive.fingerprint:
                known.add(dive.fingerprint)  # the same dive twice in one .zip is added once
            dives.append(dive)
    except CorruptLog as exc:
        raise NotAnExport(f"{name} {exc}") from exc
    if not dives:
        raise NotAnExport(f"{name} has no .fit files in it")
    if all(dive.outcome == "skipped" for dive in dives):
        more = f" (and {len(dives) - 1} more like it)" if len(dives) > 1 else ""
        raise NotAnExport(
            f"{name} has no dive to import: {dives[0].source_id} {dives[0].reason}{more}"
        )
    return ExportReading(dives=dives, importer=GARMIN)


def _read_garmin_dive(data, name, known, load_libdc) -> DiveReading:
    def skipped(reason: str) -> DiveReading:
        return DiveReading(name, dive_number=None, outcome="skipped", reason=reason)

    try:
        ident = garmin.identify(data)
    except (CorruptLog, garmin.NotADive) as exc:
        return skipped(str(exc))
    if ident.fingerprint in known:
        return DiveReading(name, ident.dive_number, outcome="known", fingerprint=ident.fingerprint)
    lib = load_libdc()  # LibDCUnavailable propagates
    unknown = lib.descriptor(libdc.DC_FAMILY_GARMIN, ident.product) is None
    try:
        parsed = lib.parse(
            data, libdc.DC_FAMILY_GARMIN, GARMIN_FILE_IMPORT if unknown else ident.product
        )
    except libdc.LibDCError as exc:
        return skipped(f"could not be read by libdivecomputer: {exc}")
    parsed.vendor = "Garmin"
    if unknown:
        parsed.product = f"unknown model {ident.product}"
    # A moment that carries only an event has no depth: it is not a sample.
    parsed.samples = [s for s in parsed.samples if s.depth_m is not None]
    for sample in parsed.samples:
        sample.t_s -= 1  # libdivecomputer's Garmin parser counts from 1, not 0
        # The watch writes 0 where there is no stop to make.
        sample.deco_stop_m = sample.deco_stop_m or None
        sample.tts_s = sample.tts_s or None
    lat, lon = ident.gps or (None, None)
    return DiveReading(
        name,
        ident.dive_number,
        outcome="new",
        fingerprint=ident.fingerprint,
        serial=ident.serial,
        log=data,
        parsed=parsed,
        gps_lat=lat,
        gps_lon=lon,
    )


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
    return {"importer": reading.importer, "dives": [_dive_to_json(d) for d in reading.dives]}


def _dive_to_json(dive: DiveReading) -> dict:
    out: dict = {name: getattr(dive, name) for name in TEXT_FIELDS}
    out["dive_number"] = dive.dive_number
    out["outcome"] = dive.outcome
    out["gps"] = None if dive.gps_lat is None else [dive.gps_lat, dive.gps_lon]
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
    importer = obj.get("importer", SHEARWATER)
    if type(importer) is not str or importer not in IMPORTERS:
        raise BadReading(f"unknown importer {importer!r}")
    return ExportReading(dives=[_dive_from_json(d) for d in dives], importer=importer)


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
    lat, lon = _position(obj.get("gps"))
    return DiveReading(
        dive_number=_optional(_int, obj.get("dive_number"), "dive_number"),
        outcome=outcome,
        log=log,
        parsed=parsed,
        gps_lat=lat,
        gps_lon=lon,
        **text,
    )


def _position(obj) -> tuple[float, float] | tuple[None, None]:
    if obj is None:
        return None, None
    pair = _list(obj, "gps", 2)
    if len(pair) != 2:
        raise BadReading("gps is not a latitude and a longitude")
    lat, lon = (_number(value, "gps") for value in pair)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise BadReading("gps is off the globe")
    return lat, lon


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
