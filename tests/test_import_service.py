"""The import service against the committed fixture (real Peregrine bytes)."""

import gzip
import hashlib
import json
import os
import sqlite3
import struct
from pathlib import Path

import pytest

from thermocline import libdc
from thermocline.importers.reading import InProcessReader
from thermocline.importers.service import import_shearwater_cloud
from thermocline.importers.shearwater import NotShearwaterCloudDB, decompress_log

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "shearwater-import" / "two_dives.db"
DIVE_A = "902036651750269772"
DIVE_B = "902036651776537151"
CORRUPT = "999999999999999999"
FP_A = "95606608:6852ff4c"
FP_B = "95606608:69e3ce3f"

HAVE_LIBDC = libdc.find_library(os.environ.get("THERMOCLINE_LIBDC"), REPO_ROOT) is not None


def needs_libdc(test):
    skip = pytest.mark.skipif(not HAVE_LIBDC, reason="libdivecomputer not built")
    return pytest.mark.libdc(skip(test))


def reader(libdc_path: str | None = os.environ.get("THERMOCLINE_LIBDC")):
    """Reads an export the way the app does, with libdivecomputer from ``libdc_path``."""
    return InProcessReader(lambda: libdc.load(libdc_path, REPO_ROOT))


def edited_copy(tmp_path, sql, params=()):
    copy = tmp_path / "newer.db"
    copy.write_bytes(FIXTURE.read_bytes())
    with sqlite3.connect(copy) as db:
        db.execute(sql, params)
    return copy


def dive_row(conn, fingerprint):
    return conn.execute("SELECT * FROM dive WHERE fingerprint=?", (fingerprint,)).fetchone()


@needs_libdc
def test_first_import_counts(conn):
    result = import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())
    assert result.added == 2
    assert result.already == 0
    assert result.seen == 3  # A, B and the corrupt one; the deleted dive is not seen
    assert result.deleted == 1
    assert [s.dive_number for s in result.skipped] == [999]
    assert "corrupt" in result.skipped[0].reason.lower()
    assert len(result.new_dive_ids) == 2
    assert result.needs_site is True
    assert conn.execute("SELECT count(*) FROM dive").fetchone()[0] == 2


@needs_libdc
def test_dive_columns(conn):
    result = import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())
    a = dive_row(conn, FP_A)
    assert a["computer_vendor"] == "Shearwater"
    assert a["computer_model"] == "Peregrine"
    assert a["computer_serial"] == "95606608"
    assert a["dive_number"] == 26
    assert a["start_local"] == "2025-06-18T18:02:52"
    assert a["duration_s"] == 2204
    assert a["max_depth_m"] == pytest.approx(21.9456, abs=0.001)
    assert a["avg_depth_m"] == pytest.approx(11.17, abs=0.05)
    assert a["min_temp_c"] == pytest.approx(27.22, abs=0.01)
    assert a["max_temp_c"] == pytest.approx(27.78, abs=0.01)
    assert a["surface_pressure_bar"] == pytest.approx(1.013)
    assert a["dive_mode"] == "oc"
    assert json.loads(a["gases_json"]) == [{"o2": 0.32, "he": 0.0}]
    assert a["source_location"] == "Test Location"
    assert a["source_site"] == "Test Site"
    assert a["buddy"] == "Test Buddy"
    assert a["journal"] == "Test notes"
    assert a["site_id"] is None
    assert a["import_source_id"] == result.import_source_id
    b = dive_row(conn, FP_B)
    assert (b["dive_number"], b["start_local"], b["duration_s"]) == (51, "2026-04-18T18:32:31", 39)
    assert b["source_location"] is None and b["source_site"] is None
    assert b["buddy"] == "" and b["journal"] == ""


@needs_libdc
def test_samples(conn):
    import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())
    dive_id = dive_row(conn, FP_A)["id"]
    rows = conn.execute("SELECT * FROM sample WHERE dive_id=? ORDER BY t_s", (dive_id,)).fetchall()
    assert len(rows) == 227
    first = rows[0]
    assert first["t_s"] == 10  # libdc reports milliseconds; stored as seconds
    assert first["depth_m"] == pytest.approx(1.18872)
    assert first["temp_c"] == pytest.approx(27.78, abs=0.01)
    # 10 s sampling: the deepest sample is a little shallower than the header's max depth.
    assert max(r["depth_m"] for r in rows) == pytest.approx(21.70176, abs=0.001)
    cns = [r["cns"] for r in rows]
    assert all(0 <= c <= 1 for c in cns) and max(cns) == pytest.approx(0.08)
    assert all(r["ndl_s"] is not None for r in rows)
    assert all(r["tts_s"] is not None for r in rows)
    assert all(r["pressure_bar"] is None for r in rows)  # no transmitter on this dive
    assert [r["t_s"] for r in rows] == sorted({r["t_s"] for r in rows})


@needs_libdc
def test_raw_log_is_uncompressed(conn):
    import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())
    dive_id = dive_row(conn, FP_A)["id"]
    fmt, data = conn.execute(
        "SELECT format, data FROM raw_log WHERE dive_id=?", (dive_id,)
    ).fetchone()
    with sqlite3.connect(FIXTURE) as src:
        (blob,) = src.execute(
            "SELECT data_bytes_1 FROM log_data WHERE log_id=?", (DIVE_A,)
        ).fetchone()
    assert fmt == "shearwater-sw-pnf"
    assert bytes(data) == decompress_log(blob)
    assert len(data) == 10368


@needs_libdc
def test_import_source_row(conn):
    result = import_shearwater_cloud(conn, FIXTURE, owner=1, filename="export.db", read=reader())
    row = conn.execute(
        "SELECT * FROM import_source WHERE id=?", (result.import_source_id,)
    ).fetchone()
    assert row["sha256"] == hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    assert row["filename"] == "export.db"
    assert row["importer"] == "shearwater-cloud-db"
    assert (row["dives_added"], row["dives_seen"]) == (2, 3)


@needs_libdc
def test_filename_defaults_to_basename(conn):
    result = import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())
    (name,) = conn.execute(
        "SELECT filename FROM import_source WHERE id=?", (result.import_source_id,)
    ).fetchone()
    assert name == "two_dives.db"


@needs_libdc
def test_reimport_adds_nothing(conn):
    import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())
    again = import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())
    assert (again.added, again.already, again.seen) == (0, 2, 3)
    assert again.needs_site is False
    assert conn.execute("SELECT count(*) FROM dive").fetchone()[0] == 2
    assert conn.execute("SELECT count(*) FROM raw_log").fetchone()[0] == 2
    assert conn.execute("SELECT count(*) FROM import_source").fetchone()[0] == 2


@needs_libdc
def test_the_same_export_imported_by_two_people_is_two_logs(conn):
    """Re-imports stay idempotent within one person's log (ADRs 0005, 0055)."""
    conn.execute("INSERT INTO user (id, name) VALUES (2, 'B')")
    conn.commit()
    import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())
    theirs = import_shearwater_cloud(conn, FIXTURE, owner=2, read=reader())
    assert (theirs.added, theirs.already) == (2, 0)
    for table in ("dive", "sample", "raw_log", "import_source"):
        owners = conn.execute(f"SELECT user_id, count(*) FROM {table} GROUP BY user_id").fetchall()
        assert [r[0] for r in owners] == [1, 2], table
        assert owners[0][1] == owners[1][1], table
    again = import_shearwater_cloud(conn, FIXTURE, owner=2, read=reader())
    assert (again.added, again.already) == (0, 2)


@needs_libdc
def test_reimport_needs_no_libdc_for_known_dives(conn, tmp_path):
    import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())

    no_libdc = reader(str(tmp_path / "absent" / "libdivecomputer.so"))
    assert import_shearwater_cloud(conn, FIXTURE, owner=1, read=no_libdc).already == 2


@needs_libdc
def test_newer_export_never_overwrites_logbook_fields(conn, tmp_path):
    import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())
    conn.execute(
        "UPDATE dive SET buddy='Edited Buddy', journal='My own words', rating=5 WHERE fingerprint=?",
        (FP_A,),
    )
    conn.commit()
    newer = edited_copy(
        tmp_path,
        "UPDATE dive_details SET Buddy='Cloud Buddy', Notes='Cloud notes', "
        "Location='Cloud Location' WHERE DiveId=?",
        (DIVE_A,),
    )
    result = import_shearwater_cloud(conn, newer, owner=1, read=reader())
    assert result.added == 0
    a = dive_row(conn, FP_A)
    assert (a["buddy"], a["journal"], a["rating"]) == ("Edited Buddy", "My own words", 5)
    assert a["source_location"] == "Test Location"  # existing source text kept too


@needs_libdc
def test_newer_export_fills_missing_source_text(conn, tmp_path):
    import_shearwater_cloud(conn, FIXTURE, owner=1, read=reader())
    newer = edited_copy(
        tmp_path,
        "UPDATE dive_details SET Location='Later Location', Site='Later Site', "
        "Buddy='Later Buddy' WHERE DiveId=?",
        (DIVE_B,),
    )
    import_shearwater_cloud(conn, newer, owner=1, read=reader())
    b = dive_row(conn, FP_B)
    assert (b["source_location"], b["source_site"]) == ("Later Location", "Later Site")
    assert b["buddy"] == ""  # logbook field: only set on first insert


@needs_libdc
def test_libdc_parse_failure_is_skipped(conn, tmp_path):
    junk = bytearray(32 * 4)
    junk[12:16] = b"\x01\x02\x03\x04"
    junk[96] = 0xFF
    junk[96 + 13] = 9  # Peregrine, but the rest is nonsense
    blob = struct.pack("<I", len(junk)) + gzip.compress(bytes(junk))
    newer = edited_copy(
        tmp_path, "UPDATE log_data SET data_bytes_1=? WHERE log_id=?", (blob, CORRUPT)
    )
    result = import_shearwater_cloud(conn, newer, owner=1, read=reader())
    assert result.added == 2
    assert [s.dive_number for s in result.skipped] == [999]
    assert "pars" in result.skipped[0].reason.lower()


@needs_libdc
def test_unsupported_format_is_skipped(conn, tmp_path):
    newer = edited_copy(tmp_path, "UPDATE log_data SET format='sw-xml' WHERE log_id=?", (DIVE_B,))
    result = import_shearwater_cloud(conn, newer, owner=1, read=reader())
    assert result.added == 1
    reasons = {s.dive_number: s.reason for s in result.skipped}
    assert "sw-xml" in reasons[51]


def test_not_shearwater_file_changes_nothing(conn, tmp_path):
    bogus = tmp_path / "bogus.db"
    bogus.write_bytes(b"garbage" * 200)
    with pytest.raises(NotShearwaterCloudDB):
        import_shearwater_cloud(conn, bogus, owner=1, read=reader())
    assert conn.execute("SELECT count(*) FROM import_source").fetchone()[0] == 0


def test_missing_libdc_raises_and_rolls_back(conn, tmp_path):
    missing = reader(str(tmp_path / "nope.so"))
    with pytest.raises(libdc.LibDCUnavailable, match="libdivecomputer"):
        import_shearwater_cloud(conn, FIXTURE, owner=1, read=missing)
    assert conn.execute("SELECT count(*) FROM import_source").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM dive").fetchone()[0] == 0


@needs_libdc
def test_unknown_model_falls_back_to_petrel_parser(conn, tmp_path):
    with sqlite3.connect(FIXTURE) as src:
        (blob,) = src.execute(
            "SELECT data_bytes_1 FROM log_data WHERE log_id=?", (DIVE_A,)
        ).fetchone()
    log = bytearray(decompress_log(blob))
    final = max(o for o in range(0, len(log) // 32 * 32, 32) if log[o] == 0xFF)
    log[final + 13] = 200  # a model number this libdivecomputer doesn't know
    patched = struct.pack("<I", len(log)) + gzip.compress(bytes(log))
    newer = edited_copy(
        tmp_path, "UPDATE log_data SET data_bytes_1=? WHERE log_id=?", (patched, DIVE_A)
    )
    result = import_shearwater_cloud(conn, newer, owner=1, read=reader())
    assert result.added == 2
    a = dive_row(conn, FP_A)
    assert a["computer_model"] == "unknown model 200"
    assert a["duration_s"] == 2204
