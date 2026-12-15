"""Importing Garmin .fit dives (ADR 0064): the files, the CLI and the /import page."""

import io
import json
from datetime import timedelta
from pathlib import Path

import fitfile
import pytest
from test_import_service import FIXTURE, needs_libdc

FP = f"{fitfile.SERIAL}:{fitfile.fit_time(fitfile.START):08x}"


def upload(client, *files: tuple[str, bytes]):
    return client.post(
        "/import",
        data={"file": [(io.BytesIO(data), name) for name, data in files]},
        content_type="multipart/form-data",
    )


def count(conn, table="dive") -> int:
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def page(resp) -> str:
    return resp.get_data(as_text=True)


# --- one file ----------------------------------------------------------------------------


@needs_libdc
def test_a_garmin_dive_is_imported(client, conn):
    data = fitfile.dive()
    resp = upload(client, ("123_ACTIVITY.fit", data))
    assert resp.status_code == 302, page(resp)
    assert resp.headers["Location"].endswith("/inbox")
    d = conn.execute("SELECT * FROM dive").fetchone()
    assert d["fingerprint"] == FP
    assert d["computer_vendor"] == "Garmin"
    assert "Mk2" in d["computer_model"]
    assert d["computer_serial"] == str(fitfile.SERIAL)
    assert d["dive_number"] == 12
    assert d["start_local"] == "2026-03-04T10:30:00"  # the watch's wall clock, not UTC
    assert d["duration_s"] == 590
    assert d["max_depth_m"] == pytest.approx(18.0)
    assert d["avg_depth_m"] == pytest.approx(13.5)
    assert (d["min_temp_c"], d["max_temp_c"]) == (24, 27)
    assert d["dive_mode"] == "oc"
    assert json.loads(d["gases_json"]) == [{"o2": 0.32, "he": 0.0}]
    assert d["site_id"] is None
    raw = conn.execute("SELECT format, data FROM raw_log").fetchone()
    assert (raw["format"], raw["data"]) == ("garmin-fit", data)
    source = conn.execute("SELECT * FROM import_source").fetchone()
    assert (source["importer"], source["filename"]) == ("garmin-fit", "123_ACTIVITY.fit")
    assert (source["dives_added"], source["dives_seen"]) == (1, 1)


@needs_libdc
def test_the_samples_are_what_the_watch_measured(client, conn):
    upload(client, ("a.fit", fitfile.dive()))
    rows = conn.execute("SELECT * FROM sample ORDER BY t_s").fetchall()
    want = fitfile.profile()
    assert len(rows) == len(want)  # the event-only moment at the end is not a sample
    assert [r["t_s"] for r in rows] == [t for t, _, _, _ in want]
    assert [r["depth_m"] for r in rows] == pytest.approx([d for _, d, _, _ in want], abs=0.001)
    assert [r["temp_c"] for r in rows] == [t for _, _, t, _ in want]
    assert [r["ndl_s"] for r in rows] == [n for _, _, _, n in want]
    # The watch writes 0 for "no stop" and "no time to surface"; the log says nothing then.
    assert {r["deco_stop_m"] for r in rows} == {None}
    assert {r["tts_s"] for r in rows} == {None}


@needs_libdc
def test_importing_it_again_adds_nothing_and_keeps_your_words(client, conn):
    upload(client, ("a.fit", fitfile.dive()))
    conn.execute("UPDATE dive SET journal = 'Saw a turtle', dive_number = 99")
    conn.commit()
    resp = upload(client, ("renamed.fit", fitfile.dive()))
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/")
    d = conn.execute("SELECT journal, dive_number FROM dive").fetchall()
    assert [tuple(r) for r in d] == [("Saw a turtle", 99)]


@needs_libdc
def test_a_model_libdivecomputer_does_not_know_still_imports(client, conn):
    upload(client, ("a.fit", fitfile.dive(product=65000, number=None)))
    d = conn.execute("SELECT * FROM dive").fetchone()
    assert (d["computer_vendor"], d["computer_model"]) == ("Garmin", "unknown model 65000")
    assert d["dive_number"] is None
    assert d["max_depth_m"] == pytest.approx(18.0)


@needs_libdc
def test_a_big_endian_file_reads_the_same(client, conn):
    upload(client, ("a.fit", fitfile.dive(order=">", exit=(12.5, -68.25))))
    d = conn.execute("SELECT fingerprint, gps_lat, gps_lon FROM dive").fetchone()
    assert d["fingerprint"] == FP
    assert (d["gps_lat"], d["gps_lon"]) == pytest.approx((12.5, -68.25), abs=1e-6)


# --- where the watch had a GPS fix --------------------------------------------------------


@needs_libdc
@pytest.mark.parametrize(
    ("entry", "exit", "want"),
    [
        ((12.1, -68.2), (12.2, -68.3), (12.1, -68.2)),  # where the dive started, if known
        (None, (12.2, -68.3), (12.2, -68.3)),  # else where it ended
        (None, None, None),
    ],
)
def test_the_gps_fix_is_kept_and_never_becomes_a_site(client, conn, entry, exit, want):
    upload(client, ("a.fit", fitfile.dive(entry=entry, exit=exit)))
    d = conn.execute("SELECT * FROM dive").fetchone()
    if want is None:
        assert (d["gps_lat"], d["gps_lon"]) == (None, None)
    else:
        assert (d["gps_lat"], d["gps_lon"]) == pytest.approx(want, abs=1e-6)
    assert d["site_id"] is None and count(conn, "site") == 0


# --- several files, and Garmin Connect's zip -----------------------------------------------


def three_dives() -> list[tuple[str, bytes]]:
    return [
        (f"{n}.fit", fitfile.dive(start=fitfile.START + timedelta(hours=3 * n), number=n))
        for n in (1, 2, 3)
    ]


@needs_libdc
def test_several_files_at_once(client, conn):
    resp = upload(client, *three_dives())
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/inbox")
    assert count(conn) == 3
    assert count(conn, "import_source") == 3


@needs_libdc
def test_several_files_make_one_backup(app, client):
    made = []
    app.extensions["backup"] = made.append
    upload(client, *three_dives())
    assert made == ["pre-import"]


@needs_libdc
def test_a_zip_from_garmin_connect(client, conn):
    files = dict(three_dives())
    files["__MACOSX/._1.fit"] = b"finder litter"
    files["readme.txt"] = b"not a dive"
    resp = upload(client, ("export.zip", fitfile.zipped(files)))
    assert resp.status_code == 302, page(resp)
    assert count(conn) == 3
    (added,) = conn.execute("SELECT dives_added FROM import_source").fetchone()
    assert added == 3


@needs_libdc
def test_a_zip_imports_its_dives_and_says_what_it_left_out(client, conn):
    files = {
        "dive.fit": fitfile.dive(),
        "run.fit": fitfile.dive(sport=fitfile.RUNNING, sub_sport=0),
        "broken.fit": fitfile.dive()[:-40],
    }
    resp = upload(client, ("export.zip", fitfile.zipped(files)))
    assert count(conn) == 1
    assert resp.status_code == 200
    html = page(resp)
    assert "Added 1 dive" in html
    assert "run.fit" in html and "not a dive" in html
    assert "broken.fit" in html
    assert 'href="/inbox"' in html


@needs_libdc
def test_one_bad_file_does_not_stop_the_others(client, conn):
    good = three_dives()
    resp = upload(client, good[0], ("notes.txt", b"hello" * 20), good[1])
    assert count(conn) == 2
    assert resp.status_code == 200
    assert "Added 2 dives" in page(resp) and "notes.txt" in page(resp)


@needs_libdc
def test_shearwater_and_garmin_together(client, conn):
    resp = upload(client, ("export.db", FIXTURE.read_bytes()), ("a.fit", fitfile.dive()))
    assert count(conn) == 3
    vendors = {r[0] for r in conn.execute("SELECT DISTINCT computer_vendor FROM dive")}
    assert vendors == {"Shearwater", "Garmin"}
    assert resp.status_code in (200, 302)


# --- what is refused -----------------------------------------------------------------------


def damaged() -> bytes:
    data = bytearray(fitfile.dive())
    data[200] ^= 0xFF
    return bytes(data)


@pytest.mark.parametrize(
    ("name", "data", "says"),
    [
        ("run.fit", fitfile.dive(sport=fitfile.RUNNING, sub_sport=0), "not a dive"),
        ("short.fit", fitfile.dive()[:-40], "incomplete"),
        ("damaged.fit", damaged(), "damaged"),
        ("suunto.fit", fitfile.dive(manufacturer=23), "Garmin"),
        ("noserial.fit", fitfile.dive(serial=0), "serial"),
        ("empty.zip", fitfile.zipped({"readme.txt": b"x"}), "no .fit"),
        ("bad.zip", b"PK\x03\x04" + b"\x00" * 100, "zip"),
        ("photo.jpg", b"\xff\xd8 not an export" * 20, "Garmin"),
    ],
)
def test_a_file_without_a_readable_dive_is_400(client, conn, name, data, says):
    resp = upload(client, (name, data))
    assert resp.status_code == 400
    assert name in page(resp) and says in page(resp)
    assert count(conn) == 0 and count(conn, "import_source") == 0


def test_a_zip_bomb_is_refused(client, conn):
    from thermocline.importers.shearwater import MAX_LOG_SIZE

    bomb = fitfile.zipped({"big.fit": b"\0" * (MAX_LOG_SIZE + 1)})
    resp = upload(client, ("bomb.zip", bomb))
    assert resp.status_code == 400
    assert "too large" in page(resp)
    assert count(conn) == 0


# --- the CLI ------------------------------------------------------------------------------


@needs_libdc
def test_cli_imports_several_files(runner, conn, tmp_path):
    paths = []
    for name, data in three_dives():
        path: Path = tmp_path / name
        path.write_bytes(data)
        paths.append(str(path))
    first = runner.invoke(args=["import-dives", *paths])
    assert first.exit_code == 0, first.output
    assert "added 3, already had 0" in first.output
    again = runner.invoke(args=["import-dives", *paths])
    assert "added 0, already had 3" in again.output
    assert count(conn) == 3


@needs_libdc
def test_cli_names_the_file_it_could_not_import(runner, conn, tmp_path):
    good, bad = tmp_path / "good.fit", tmp_path / "bad.fit"
    good.write_bytes(fitfile.dive())
    bad.write_bytes(fitfile.dive(sport=fitfile.RUNNING, sub_sport=0))
    result = runner.invoke(args=["import-dives", str(bad), str(good)])
    assert result.exit_code == 1
    assert "bad.fit" in result.output and "added 1" in result.output
    assert count(conn) == 1


# --- the page -----------------------------------------------------------------------------


def test_the_page_takes_garmin_files(client):
    html = page(client.get("/import"))
    assert "Garmin" in html and "Shearwater" in html
    assert " multiple" in html and ".fit" in html and ".zip" in html
