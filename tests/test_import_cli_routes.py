"""`flask import-shearwater` and the /import page (docs/api.md "Import")."""

import io
import os
from pathlib import Path

import pytest

from thermocline import libdc

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "shearwater-import" / "two_dives.db"
HAVE_LIBDC = libdc.find_library(os.environ.get("THERMOCLINE_LIBDC"), REPO_ROOT) is not None


def needs_libdc(test):
    skip = pytest.mark.skipif(not HAVE_LIBDC, reason="libdivecomputer not built")
    return pytest.mark.libdc(skip(test))


def upload(client, data: bytes, name="export.db"):
    return client.post(
        "/import",
        data={"file": (io.BytesIO(data), name)},
        content_type="multipart/form-data",
    )


# --- CLI ---------------------------------------------------------------------------


@needs_libdc
def test_cli_import_then_reimport(runner, conn):
    first = runner.invoke(args=["import-shearwater", str(FIXTURE)])
    assert first.exit_code == 0, first.output
    assert "added 2, already had 0" in first.output
    assert "999" in first.output  # the corrupt dive is reported
    second = runner.invoke(args=["import-shearwater", str(FIXTURE)])
    assert second.exit_code == 0, second.output
    assert "added 0, already had 2" in second.output
    assert conn.execute("SELECT count(*) FROM dive").fetchone()[0] == 2


def test_cli_rejects_non_shearwater_file(runner, tmp_path):
    bogus = tmp_path / "bogus.db"
    bogus.write_text("hello\n" * 100)
    result = runner.invoke(args=["import-shearwater", str(bogus)])
    assert result.exit_code == 1
    assert "not a Shearwater Cloud database" in result.output


def test_cli_missing_path(runner, tmp_path):
    result = runner.invoke(args=["import-shearwater", str(tmp_path / "missing.db")])
    assert result.exit_code != 0
    assert "does not exist" in result.output


def test_cli_reports_missing_libdc(app, runner, conn, tmp_path):
    app.config["LIBDC_PATH"] = str(tmp_path / "absent" / "libdivecomputer.so")
    result = runner.invoke(args=["import-shearwater", str(FIXTURE)])
    assert result.exit_code == 1
    assert "libdivecomputer" in result.output
    assert conn.execute("SELECT count(*) FROM dive").fetchone()[0] == 0


# --- /import page ---------------------------------------------------------------------


def test_import_page_has_upload_form(client):
    resp = client.get("/import")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'enctype="multipart/form-data"' in html
    assert 'type="file"' in html and 'name="file"' in html
    assert 'class="topbar"' in html  # extends base.html


def test_post_without_file_is_400(client):
    resp = client.post("/import", data={}, content_type="multipart/form-data")
    assert resp.status_code == 400
    assert "choose" in resp.get_data(as_text=True).lower()


def test_post_non_shearwater_file_is_400(client, conn):
    resp = upload(client, b"definitely not sqlite" * 50, "photo.jpg")
    assert resp.status_code == 400
    assert "not a Shearwater Cloud database" in resp.get_data(as_text=True)
    assert conn.execute("SELECT count(*) FROM import_source").fetchone()[0] == 0


def test_post_with_missing_libdc_is_503(app, client, tmp_path):
    app.config["LIBDC_PATH"] = str(tmp_path / "absent" / "libdivecomputer.so")
    resp = upload(client, FIXTURE.read_bytes())
    assert resp.status_code == 503
    assert "libdivecomputer" in resp.get_data(as_text=True)


@needs_libdc
def test_post_imports_and_redirects_to_inbox(client, conn):
    resp = upload(client, FIXTURE.read_bytes(), "my export.db")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/inbox")
    assert conn.execute("SELECT count(*) FROM dive").fetchone()[0] == 2
    (name,) = conn.execute("SELECT filename FROM import_source").fetchone()
    assert name == "my export.db"


@needs_libdc
def test_post_with_no_new_dives_redirects_home(client):
    upload(client, FIXTURE.read_bytes())
    resp = upload(client, FIXTURE.read_bytes())
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")
    assert not resp.headers["Location"].endswith("/inbox")

