"""Reading the Shearwater Cloud export itself: no libdivecomputer needed."""

import gzip
import sqlite3
import struct
from pathlib import Path

import pytest

from thermocline.importers.shearwater import (
    CorruptLog,
    NotShearwaterCloudDB,
    decompress_log,
    final_record_offset,
    log_identity,
    read_cloud_db,
)

FIXTURE = Path(__file__).parent / "fixtures" / "shearwater-import" / "two_dives.db"
DIVE_A = "902036651750269772"  # real Peregrine dive, #26, 21.9 m
DIVE_B = "902036651776537151"  # real short dive, #51
DELETED = "902036651750428952"
CORRUPT = "999999999999999999"


def fixture_blob(dive_id):
    with sqlite3.connect(FIXTURE) as db:
        (blob,) = db.execute(
            "SELECT data_bytes_1 FROM log_data WHERE log_id=?", (dive_id,)
        ).fetchone()
    return blob


def wrap(raw: bytes) -> bytes:
    return struct.pack("<I", len(raw)) + gzip.compress(raw)


def test_decompress_real_log_uses_length_prefix():
    blob = fixture_blob(DIVE_A)
    log = decompress_log(blob)
    assert len(log) == struct.unpack("<I", blob[:4])[0] == 10368


@pytest.mark.parametrize(
    "blob",
    [
        b"",
        b"\x01\x00",
        struct.pack("<I", 0) + gzip.compress(b""),
        struct.pack("<I", 99) + gzip.compress(b"x" * 10),  # length disagrees with stream
        struct.pack("<I", 10) + b"not gzip at all",
    ],
    ids=["empty", "short", "zero-length", "length-mismatch", "not-gzip"],
)
def test_decompress_rejects_bad_blobs(blob):
    with pytest.raises(CorruptLog):
        decompress_log(blob)


def test_decompress_rejects_truncated_real_blob():
    with pytest.raises(CorruptLog):
        decompress_log(fixture_blob(CORRUPT))


def test_final_record_is_last_0xff_record():
    log = bytearray(32 * 4)
    log[32] = 0xFF
    log[64] = 0xFF
    log[65] = 0xFF  # not record-aligned: ignored
    assert final_record_offset(bytes(log)) == 64
    assert final_record_offset(bytes(32 * 3)) is None


def test_identity_of_real_log():
    ident = log_identity(decompress_log(fixture_blob(DIVE_A)))
    assert ident.serial == "95606608"
    assert ident.fingerprint_hex == "6852ff4c"
    assert ident.model == 9  # Peregrine
    assert ident.fingerprint == "95606608:6852ff4c"


def test_identity_of_synthetic_log():
    log = bytearray(32 * 3)
    log[12:16] = bytes.fromhex("deadbeef")
    log[64] = 0xFF
    log[66:70] = (0x0012ABCD).to_bytes(4, "big")
    log[64 + 13] = 7
    ident = log_identity(bytes(log))
    assert (ident.serial, ident.fingerprint_hex, ident.model) == ("0012abcd", "deadbeef", 7)


@pytest.mark.parametrize("log", [b"\x00" * 15, bytes(32 * 3)], ids=["too-short", "no-final"])
def test_identity_rejects_unusable_logs(log):
    with pytest.raises(CorruptLog):
        log_identity(log)


def test_read_cloud_db_fixture():
    export = read_cloud_db(FIXTURE)
    by_id = {d.source_id: d for d in export.dives}
    assert set(by_id) == {DIVE_A, DIVE_B, DELETED, CORRUPT}
    assert export.deleted == {DELETED}
    a = by_id[DIVE_A]
    assert a.dive_number == 26
    assert a.format == "sw-pnf"
    assert (a.location, a.site, a.buddy, a.notes) == (
        "Test Location",
        "Test Site",
        "Test Buddy",
        "Test notes",
    )
    assert a.blob == fixture_blob(DIVE_A)
    assert by_id[DIVE_B].buddy == ""


def test_read_cloud_db_without_deleted_table(tmp_path):
    copy = tmp_path / "copy.db"
    copy.write_bytes(FIXTURE.read_bytes())
    with sqlite3.connect(copy) as db:
        db.execute("DROP TABLE DeletedLogs")
    assert read_cloud_db(copy).deleted == set()


def test_read_cloud_db_does_not_modify_the_file(tmp_path):
    copy = tmp_path / "copy.db"
    copy.write_bytes(FIXTURE.read_bytes())
    read_cloud_db(copy)
    assert copy.read_bytes() == FIXTURE.read_bytes()


def test_not_a_database(tmp_path):
    bogus = tmp_path / "notes.db"
    bogus.write_text("this is not sqlite\n" * 100)
    with pytest.raises(NotShearwaterCloudDB, match="Shearwater Cloud"):
        read_cloud_db(bogus)


def test_sqlite_without_shearwater_tables(tmp_path):
    other = tmp_path / "other.db"
    with sqlite3.connect(other) as db:
        db.execute("CREATE TABLE dives (id INTEGER)")
    with pytest.raises(NotShearwaterCloudDB, match="dive_details"):
        read_cloud_db(other)
