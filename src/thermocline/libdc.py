"""ctypes binding to Subsurface's libdivecomputer fork (built by ``scripts/build-libdc.sh``).

Only the parser API is bound: give it the raw bytes a dive computer returned and a
descriptor (vendor family + model number), get back header fields and samples. Struct
layouts mirror ``include/libdivecomputer/parser.h`` and ``datetime.h`` at the commit
pinned in the build script; check them again whenever ``LIBDC_COMMIT`` changes.

Units are as libdivecomputer reports them (metres, Celsius, bar, seconds) except
``DC_SAMPLE_TIME``, which this fork reports in milliseconds; ``ParsedDive`` converts it.
"""

from __future__ import annotations

import ctypes as C
import functools
import itertools
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --- enums (parser.h, common.h) -------------------------------------------------------

DC_STATUS_SUCCESS = 0
DC_STATUS_DONE = 1
DC_STATUS_UNSUPPORTED = -1
_STATUS_NAMES = {
    0: "success",
    1: "done",
    -1: "unsupported",
    -2: "invalid arguments",
    -3: "out of memory",
    -4: "no device",
    -5: "access denied",
    -6: "input/output error",
    -7: "timeout",
    -8: "protocol error",
    -9: "data format error",
    -10: "cancelled",
}

DC_FAMILY_SHEARWATER_PREDATOR = 10 << 16
DC_FAMILY_SHEARWATER_PETREL = DC_FAMILY_SHEARWATER_PREDATOR + 1
DC_FAMILY_GARMIN = 100 << 16

(
    DC_SAMPLE_TIME,
    DC_SAMPLE_DEPTH,
    DC_SAMPLE_PRESSURE,
    DC_SAMPLE_TEMPERATURE,
    DC_SAMPLE_EVENT,
    DC_SAMPLE_RBT,
    DC_SAMPLE_HEARTBEAT,
    DC_SAMPLE_BEARING,
    DC_SAMPLE_VENDOR,
    DC_SAMPLE_SETPOINT,
    DC_SAMPLE_PPO2,
    DC_SAMPLE_CNS,
    DC_SAMPLE_DECO,
    DC_SAMPLE_GASMIX,
    DC_SAMPLE_TTS,
    DC_SAMPLE_LOCATION,
) = range(16)

(
    DC_FIELD_DIVETIME,
    DC_FIELD_MAXDEPTH,
    DC_FIELD_AVGDEPTH,
    DC_FIELD_GASMIX_COUNT,
    DC_FIELD_GASMIX,
    DC_FIELD_SALINITY,
    DC_FIELD_ATMOSPHERIC,
    DC_FIELD_TEMPERATURE_SURFACE,
    DC_FIELD_TEMPERATURE_MINIMUM,
    DC_FIELD_TEMPERATURE_MAXIMUM,
    DC_FIELD_TANK_COUNT,
    DC_FIELD_TANK,
    DC_FIELD_DIVEMODE,
) = range(13)

DIVEMODES = {0: "freedive", 1: "gauge", 2: "oc", 3: "ccr", 4: "scr"}
DC_DECO_NDL, DC_DECO_SAFETYSTOP, DC_DECO_DECOSTOP, DC_DECO_DEEPSTOP = range(4)
DC_USAGE_DILUENT = 2
DC_SENSOR_NONE = 0xFFFFFFFF


# --- structs (parser.h, datetime.h) ---------------------------------------------------


class DCDateTime(C.Structure):
    _fields_ = [
        ("year", C.c_int),
        ("month", C.c_int),
        ("day", C.c_int),
        ("hour", C.c_int),
        ("minute", C.c_int),
        ("second", C.c_int),
        ("timezone", C.c_int),
    ]


class DCGasmix(C.Structure):
    _fields_ = [
        ("helium", C.c_double),
        ("oxygen", C.c_double),
        ("nitrogen", C.c_double),
        ("usage", C.c_int),  # dc_usage_t
    ]


class DCTank(C.Structure):
    _fields_ = [
        ("gasmix", C.c_uint),
        ("type", C.c_uint),  # dc_tankinfo_t
        ("volume", C.c_double),
        ("workpressure", C.c_double),
        ("beginpressure", C.c_double),
        ("endpressure", C.c_double),
        ("usage", C.c_int),  # dc_tank_usage_t
    ]


class DCSalinity(C.Structure):
    _fields_ = [("type", C.c_int), ("density", C.c_double)]


class _Pressure(C.Structure):
    _fields_ = [("tank", C.c_uint), ("value", C.c_double)]


class _Event(C.Structure):
    _fields_ = [
        ("type", C.c_uint),
        ("time", C.c_uint),
        ("flags", C.c_uint),
        ("value", C.c_uint),
        ("name", C.c_char_p),
    ]


class _Vendor(C.Structure):
    _fields_ = [("type", C.c_uint), ("size", C.c_uint), ("data", C.c_void_p)]


class _PPO2(C.Structure):
    _fields_ = [("sensor", C.c_uint), ("value", C.c_double)]


class _Deco(C.Structure):
    _fields_ = [
        ("type", C.c_uint),
        ("time", C.c_uint),
        ("depth", C.c_double),
        ("tts", C.c_uint),
    ]


class _Location(C.Structure):
    _fields_ = [("latitude", C.c_double), ("longitude", C.c_double), ("altitude", C.c_double)]


class DCSampleValue(C.Union):
    _fields_ = [
        ("time", C.c_uint),  # milliseconds in this fork (seconds for DC_SAMPLE_TTS)
        ("depth", C.c_double),
        ("pressure", _Pressure),
        ("temperature", C.c_double),
        ("event", _Event),
        ("rbt", C.c_uint),
        ("heartbeat", C.c_uint),
        ("bearing", C.c_uint),
        ("vendor", _Vendor),
        ("setpoint", C.c_double),
        ("ppo2", _PPO2),
        ("cns", C.c_double),
        ("deco", _Deco),
        ("gasmix", C.c_uint),
        ("location", _Location),
    ]


SAMPLE_CALLBACK = C.CFUNCTYPE(None, C.c_int, C.POINTER(DCSampleValue), C.c_void_p)


# --- errors and results ---------------------------------------------------------------


class LibDCError(Exception):
    """libdivecomputer refused or failed to parse a log."""


class LibDCUnavailable(LibDCError):
    """The shared library is not built or cannot be loaded."""


@dataclass
class Sample:
    t_s: int
    depth_m: float | None = None
    temp_c: float | None = None
    pressure_bar: float | None = None
    ppo2: float | None = None
    cns: float | None = None
    ndl_s: int | None = None
    deco_stop_m: float | None = None
    tts_s: int | None = None


@dataclass
class ParsedDive:
    vendor: str
    product: str
    start_local: str | None  # ISO 8601 wall-clock, no offset
    duration_s: int | None
    max_depth_m: float | None
    avg_depth_m: float | None
    min_temp_c: float | None
    max_temp_c: float | None
    surface_pressure_bar: float | None
    dive_mode: str | None
    gases: list[dict] = field(default_factory=list)
    samples: list[Sample] = field(default_factory=list)


# --- library loading ------------------------------------------------------------------


def library_candidates(config_path: str | None, repo_root: str | Path | None) -> list[Path]:
    """Where to look: the configured path only if set, else the repo's vendor build."""
    if config_path:
        return [Path(config_path)]
    if repo_root is None:
        return []
    lib = Path(repo_root) / "vendor" / "libdc-install" / "lib"
    exts = ("dylib", "so") if sys.platform == "darwin" else ("so", "dylib")
    return [lib / f"libdivecomputer.{ext}" for ext in exts]


def find_library(config_path: str | None, repo_root: str | Path | None) -> Path | None:
    for path in library_candidates(config_path, repo_root):
        if path.is_file():
            return path
    return None


def load(config_path: str | None, repo_root: str | Path | None) -> LibDC:
    path = find_library(config_path, repo_root)
    if path is None:
        tried = ", ".join(str(p) for p in library_candidates(config_path, repo_root)) or "nowhere"
        raise LibDCUnavailable(
            "libdivecomputer is not available (looked at "
            f"{tried}). Build it with scripts/build-libdc.sh or set THERMOCLINE_LIBDC."
        )
    return _load_path(str(path.resolve()))


@functools.lru_cache(maxsize=4)
def _load_path(path: str) -> LibDC:
    return LibDC(path)


def _status(rc: int) -> str:
    return _STATUS_NAMES.get(rc, f"status {rc}")


class LibDC:
    """One loaded library and one ``dc_context_t``. Load through :func:`load`."""

    def __init__(self, path: str):
        try:
            self.lib = lib = C.CDLL(path)
        except OSError as exc:
            raise LibDCUnavailable(f"cannot load libdivecomputer from {path}: {exc}") from exc
        self.path = path
        vp = C.c_void_p
        sigs = {
            "dc_context_new": (C.c_int, [C.POINTER(vp)]),
            "dc_context_set_loglevel": (C.c_int, [vp, C.c_int]),
            "dc_descriptor_iterator_new": (C.c_int, [C.POINTER(vp), vp]),
            "dc_iterator_next": (C.c_int, [vp, C.POINTER(vp)]),
            "dc_iterator_free": (C.c_int, [vp]),
            "dc_descriptor_free": (None, [vp]),
            "dc_descriptor_get_vendor": (C.c_char_p, [vp]),
            "dc_descriptor_get_product": (C.c_char_p, [vp]),
            "dc_descriptor_get_type": (C.c_int, [vp]),
            "dc_descriptor_get_model": (C.c_uint, [vp]),
            "dc_parser_new2": (C.c_int, [C.POINTER(vp), vp, vp, C.c_char_p, C.c_size_t]),
            "dc_parser_get_datetime": (C.c_int, [vp, C.POINTER(DCDateTime)]),
            "dc_parser_get_field": (C.c_int, [vp, C.c_int, C.c_uint, vp]),
            "dc_parser_samples_foreach": (C.c_int, [vp, SAMPLE_CALLBACK, vp]),
            "dc_parser_destroy": (C.c_int, [vp]),
        }
        for name, (restype, argtypes) in sigs.items():
            fn = getattr(lib, name)
            fn.restype = restype
            fn.argtypes = argtypes

        self.ctx = vp()
        rc = lib.dc_context_new(C.byref(self.ctx))
        if rc != DC_STATUS_SUCCESS:
            raise LibDCUnavailable(f"dc_context_new failed: {_status(rc)}")
        lib.dc_context_set_loglevel(self.ctx, 0)  # DC_LOGLEVEL_NONE: errors come back as status
        self._descriptors = self._load_descriptors()

    def _load_descriptors(self) -> dict[tuple[int, int], tuple[C.c_void_p, str, str]]:
        """(family, model) -> (descriptor, vendor, product). Kept for the process lifetime."""
        lib = self.lib
        it = C.c_void_p()
        rc = lib.dc_descriptor_iterator_new(C.byref(it), self.ctx)
        if rc != DC_STATUS_SUCCESS:
            raise LibDCUnavailable(f"dc_descriptor_iterator_new failed: {_status(rc)}")
        found: dict[tuple[int, int], tuple[C.c_void_p, str, str]] = {}
        try:
            while True:
                desc = C.c_void_p()
                if lib.dc_iterator_next(it, C.byref(desc)) != DC_STATUS_SUCCESS:
                    break
                key = (lib.dc_descriptor_get_type(desc), lib.dc_descriptor_get_model(desc))
                if key not in found:
                    vendor = (lib.dc_descriptor_get_vendor(desc) or b"").decode()
                    product = (lib.dc_descriptor_get_product(desc) or b"").decode()
                    found[key] = (desc, vendor, product)
                else:
                    lib.dc_descriptor_free(desc)
        finally:
            lib.dc_iterator_free(it)
        return found

    def descriptor(self, family: int, model: int) -> tuple[C.c_void_p, str, str] | None:
        return self._descriptors.get((family, model))

    def parse(self, data: bytes, family: int, model: int) -> ParsedDive:
        found = self.descriptor(family, model)
        if found is None:
            raise LibDCError(f"no libdivecomputer descriptor for family {family:#x} model {model}")
        desc, vendor, product = found
        lib = self.lib
        parser = C.c_void_p()
        rc = lib.dc_parser_new2(C.byref(parser), self.ctx, desc, data, len(data))
        if rc != DC_STATUS_SUCCESS:
            raise LibDCError(f"dc_parser_new2: {_status(rc)}")
        try:
            return self._read(parser, vendor, product)
        finally:
            lib.dc_parser_destroy(parser)

    # -- reading one parser -------------------------------------------------------------

    def _field(self, parser, ftype: int, ctype, flags: int = 0):
        """Return the field value, or None when the parser doesn't report it."""
        value = ctype()
        rc = self.lib.dc_parser_get_field(parser, ftype, flags, C.byref(value))
        if rc == DC_STATUS_UNSUPPORTED:
            return None
        if rc != DC_STATUS_SUCCESS:
            raise LibDCError(f"dc_parser_get_field({ftype}): {_status(rc)}")
        return value

    def _read(self, parser, vendor: str, product: str) -> ParsedDive:
        lib = self.lib
        dt = DCDateTime()
        rc = lib.dc_parser_get_datetime(parser, C.byref(dt))
        if rc != DC_STATUS_SUCCESS:
            raise LibDCError(f"dc_parser_get_datetime: {_status(rc)}")
        start = (
            f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}"
            f"T{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}"
        )

        def val(ftype, ctype):
            v = self._field(parser, ftype, ctype)
            return None if v is None else v.value

        duration = val(DC_FIELD_DIVETIME, C.c_uint)
        max_depth = val(DC_FIELD_MAXDEPTH, C.c_double)
        avg_depth = val(DC_FIELD_AVGDEPTH, C.c_double)
        atmospheric = val(DC_FIELD_ATMOSPHERIC, C.c_double)
        tmin = val(DC_FIELD_TEMPERATURE_MINIMUM, C.c_double)
        tmax = val(DC_FIELD_TEMPERATURE_MAXIMUM, C.c_double)
        mode = val(DC_FIELD_DIVEMODE, C.c_int)

        gases = []
        ngas = val(DC_FIELD_GASMIX_COUNT, C.c_uint) or 0
        for i in range(ngas):
            g = self._field(parser, DC_FIELD_GASMIX, DCGasmix, i)
            if g is None:
                continue
            gas = {"o2": round(g.oxygen, 4), "he": round(g.helium, 4)}
            if g.usage == DC_USAGE_DILUENT:
                gas["diluent"] = True
            gases.append(gas)

        samples = self._samples(parser)

        if avg_depth is None:
            avg_depth = _time_weighted_mean(samples)
        temps = [s.temp_c for s in samples if s.temp_c is not None]
        if tmin is None and temps:
            tmin = min(temps)
        if tmax is None and temps:
            tmax = max(temps)

        return ParsedDive(
            vendor=vendor,
            product=product,
            start_local=start,
            duration_s=duration,
            max_depth_m=max_depth,
            avg_depth_m=avg_depth,
            min_temp_c=tmin,
            max_temp_c=tmax,
            surface_pressure_bar=atmospheric,
            dive_mode=DIVEMODES.get(mode) if mode is not None else None,
            gases=gases,
            samples=samples,
        )

    def _samples(self, parser) -> list[Sample]:
        rows: list[dict] = []

        def on_sample(stype, value_p, _ud):
            v = value_p.contents
            if stype == DC_SAMPLE_TIME:
                rows.append({"t_ms": v.time, "pressure": {}, "ppo2": {}})
                return
            if not rows:
                return  # value before the first time stamp: nothing to attach it to
            row = rows[-1]
            if stype == DC_SAMPLE_DEPTH:
                row["depth_m"] = v.depth
            elif stype == DC_SAMPLE_TEMPERATURE:
                row["temp_c"] = v.temperature
            elif stype == DC_SAMPLE_PRESSURE:
                row["pressure"][v.pressure.tank] = v.pressure.value
            elif stype == DC_SAMPLE_PPO2:
                row["ppo2"][v.ppo2.sensor] = v.ppo2.value
            elif stype == DC_SAMPLE_CNS:
                row["cns"] = v.cns
            elif stype == DC_SAMPLE_DECO:
                d = v.deco
                if d.type == DC_DECO_NDL:
                    row["ndl_s"] = d.time
                elif d.type in (DC_DECO_DECOSTOP, DC_DECO_DEEPSTOP):
                    row["deco_stop_m"] = d.depth
                row["tts_s"] = d.tts  # this fork's extension to the deco struct, seconds
            elif stype == DC_SAMPLE_TTS:
                row["tts_s"] = v.time  # seconds for this sample type

        callback = SAMPLE_CALLBACK(on_sample)
        rc = self.lib.dc_parser_samples_foreach(parser, callback, None)
        if rc != DC_STATUS_SUCCESS:
            raise LibDCError(f"dc_parser_samples_foreach: {_status(rc)}")

        tanks = sorted({t for r in rows for t in r["pressure"]})
        first_tank = tanks[0] if tanks else None
        by_time: dict[int, Sample] = {}
        for r in rows:
            ppo2 = r["ppo2"]
            if DC_SENSOR_NONE in ppo2:
                ppo2_value = ppo2[DC_SENSOR_NONE]
            elif ppo2:
                ppo2_value = sum(ppo2.values()) / len(ppo2)
            else:
                ppo2_value = None
            t_s = round(r["t_ms"] / 1000)
            if t_s in by_time and len(r) == 3 and not r["pressure"] and not ppo2:
                continue  # only a time (a Garmin event or summary): keep that second's sample
            # Two raw samples landing on the same whole second: keep the later one.
            by_time[t_s] = Sample(
                t_s=t_s,
                depth_m=r.get("depth_m"),
                temp_c=r.get("temp_c"),
                pressure_bar=r["pressure"].get(first_tank) if first_tank is not None else None,
                ppo2=ppo2_value,
                cns=r.get("cns"),
                ndl_s=r.get("ndl_s"),
                deco_stop_m=r.get("deco_stop_m"),
                tts_s=r.get("tts_s"),
            )
        return [by_time[t] for t in sorted(by_time)]


def _time_weighted_mean(samples: list[Sample]) -> float | None:
    pts = [(s.t_s, s.depth_m) for s in samples if s.depth_m is not None]
    if len(pts) < 2:
        return pts[0][1] if pts else None
    area = 0.0
    for (t0, d0), (t1, d1) in itertools.pairwise(pts):
        area += (t1 - t0) * (d0 + d1) / 2
    span = pts[-1][0] - pts[0][0]
    return area / span if span > 0 else None
