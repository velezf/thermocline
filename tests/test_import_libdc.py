"""The ctypes binding in thermocline.libdc."""

import os
import sqlite3
from pathlib import Path

import pytest

from thermocline import libdc
from thermocline.importers.shearwater import decompress_log

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "shearwater-import" / "two_dives.db"
HAVE_LIBDC = libdc.find_library(os.environ.get("THERMOCLINE_LIBDC"), REPO_ROOT) is not None


def needs_libdc(test):
    skip = pytest.mark.skipif(not HAVE_LIBDC, reason="libdivecomputer not built")
    return pytest.mark.libdc(skip(test))


def lib():
    return libdc.load(os.environ.get("THERMOCLINE_LIBDC"), REPO_ROOT)


def real_log(dive_id="902036651750269772"):
    with sqlite3.connect(FIXTURE) as db:
        (blob,) = db.execute(
            "SELECT data_bytes_1 FROM log_data WHERE log_id=?", (dive_id,)
        ).fetchone()
    return decompress_log(blob)


def test_configured_path_wins(tmp_path):
    assert libdc.library_candidates("/x/libdivecomputer.so", tmp_path) == [
        Path("/x/libdivecomputer.so")
    ]


def test_default_path_is_vendor_build(tmp_path):
    names = {p.name for p in libdc.library_candidates(None, tmp_path)}
    assert names == {"libdivecomputer.so", "libdivecomputer.dylib"}
    assert all(
        p.parent == tmp_path / "vendor" / "libdc-install" / "lib"
        for p in libdc.library_candidates(None, tmp_path)
    )


def test_find_library_none_when_absent(tmp_path):
    assert libdc.find_library(None, tmp_path) is None
    assert libdc.find_library(str(tmp_path / "nope.so"), REPO_ROOT) is None


def test_load_missing_library_is_clear(tmp_path):
    with pytest.raises(libdc.LibDCUnavailable, match="build-libdc.sh"):
        libdc.load(str(tmp_path / "nope.so"), None)


def test_load_non_library_file(tmp_path):
    fake = tmp_path / "libdivecomputer.so"
    fake.write_text("not an ELF")
    with pytest.raises(libdc.LibDCUnavailable, match="cannot load"):
        libdc.load(str(fake), None)


@needs_libdc
def test_struct_sizes_match_c_layout():
    import ctypes as C

    # From parser.h on LP64: dc_gasmix_t = 3 doubles + enum (padded) = 32 bytes;
    # dc_tank_t = 2 uints + 4 doubles + enum = 48; the sample union's largest member is the
    # event struct (4 uints + pointer) = 24; dc_datetime_t = 7 ints.
    assert C.sizeof(libdc.DCGasmix) == 32
    assert C.sizeof(libdc.DCTank) == 48
    assert C.sizeof(libdc.DCSampleValue) == 24
    assert C.sizeof(libdc.DCDateTime) == 28
    assert libdc._Deco.depth.offset == 8 and libdc._Deco.tts.offset == 16


@needs_libdc
def test_parse_real_peregrine_dive():
    dive = lib().parse(real_log(), libdc.DC_FAMILY_SHEARWATER_PETREL, 9)
    assert (dive.vendor, dive.product) == ("Shearwater", "Peregrine")
    assert dive.start_local == "2025-06-18T18:02:52"
    assert dive.duration_s == 2204
    assert dive.max_depth_m == pytest.approx(21.9456, abs=0.001)
    assert dive.dive_mode == "oc"
    assert dive.gases == [{"o2": 0.32, "he": 0.0}]
    assert len(dive.samples) == 227
    assert dive.samples[0].t_s == 10 and dive.samples[1].t_s == 20


@needs_libdc
def test_unknown_descriptor():
    with pytest.raises(libdc.LibDCError, match="descriptor"):
        lib().parse(real_log(), libdc.DC_FAMILY_SHEARWATER_PETREL, 250)


@needs_libdc
def test_garbage_log_raises():
    junk = bytearray(128)
    junk[96] = 0xFF
    with pytest.raises(libdc.LibDCError):
        lib().parse(bytes(junk), libdc.DC_FAMILY_SHEARWATER_PETREL, 9)
