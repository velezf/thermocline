"""Imports read the uploaded file in a separate, locked-down process (ADR 0059)."""

import io
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_import_service import FIXTURE, REPO_ROOT, needs_libdc, reader

from thermocline import libdc
from thermocline.importers.reading import read_export
from thermocline.importers.sandbox import REFUSED, SYSCALLS, ImportWorkerFailed, WorkerReader

LINUX = sys.platform.startswith("linux")
linux_only = pytest.mark.skipif(
    not LINUX, reason="seccomp and RLIMIT_AS are Linux only (CI runs these on Linux)"
)
LIBDC_PATH = os.environ.get("THERMOCLINE_LIBDC")
TABLES = ("import_source", "dive", "sample", "raw_log")


def fake_worker(code: str) -> tuple[str, ...]:
    """A stand-in for the worker program; the real worker's arguments are appended to it."""
    return (sys.executable, "-c", code)


def upload(client, data: bytes, name="export.db"):
    return client.post(
        "/import", data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data"
    )


def rows(conn) -> dict[str, int]:
    return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}


NOTHING = dict.fromkeys(TABLES, 0)


# --- the web process never parses -------------------------------------------------------


@needs_libdc
def test_an_upload_is_read_outside_the_web_process(client, conn):
    libdc._load_path.cache_clear()
    resp = upload(client, FIXTURE.read_bytes())
    assert resp.status_code == 302
    assert rows(conn)["dive"] == 2
    assert libdc._load_path.cache_info().currsize == 0, "libdivecomputer loaded in the app"


@needs_libdc
def test_the_cli_import_also_reads_outside_the_process(runner, conn):
    libdc._load_path.cache_clear()
    result = runner.invoke(args=["import-shearwater", str(FIXTURE)])
    assert result.exit_code == 0, result.output
    assert rows(conn)["dive"] == 2
    assert libdc._load_path.cache_info().currsize == 0, "libdivecomputer loaded in the app"


@needs_libdc
def test_the_worker_reads_what_an_in_process_read_would(tmp_path):
    """Everything survives the trip between the processes, floats and samples included."""
    worker = reader()(FIXTURE, frozenset({"95606608:69e3ce3f"}))
    here = read_export(FIXTURE, {"95606608:69e3ce3f"}, lambda: libdc.load(LIBDC_PATH, REPO_ROOT))
    assert worker == here
    assert {d.outcome for d in worker.dives} == {"new", "known", "skipped", "deleted"}


@needs_libdc
def test_an_export_saved_in_wal_mode_reads(conn, tmp_path):
    from thermocline.importers.service import import_dives

    copy = tmp_path / "wal.db"
    shutil.copy(FIXTURE, copy)
    with sqlite3.connect(copy) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    db.close()
    assert copy.read_bytes()[18:20] == b"\x02\x02"
    result = import_dives(conn, copy, owner=1, read=reader())
    assert result.added == 2


# --- a reader that misbehaves imports nothing -----------------------------------------


def test_a_reader_that_crashes_imports_nothing(app, client, conn):
    app.config["IMPORT_WORKER_COMMAND"] = fake_worker("import os; os.abort()")
    resp = upload(client, FIXTURE.read_bytes())
    assert resp.status_code == 422
    assert "could not be read" in resp.get_data(as_text=True)
    assert rows(conn) == NOTHING


def test_the_cli_reports_a_reader_that_crashes(app, runner, conn):
    app.config["IMPORT_WORKER_COMMAND"] = fake_worker("import os; os.abort()")
    result = runner.invoke(args=["import-shearwater", str(FIXTURE)])
    assert result.exit_code == 1
    assert "could not be read" in result.output
    assert rows(conn) == NOTHING


def test_a_reader_that_answers_nonsense_imports_nothing(app, client, conn):
    bad = {"ok": True, "reading": {"dives": [{"source_id": "1", "outcome": "new"}]}}
    app.config["IMPORT_WORKER_COMMAND"] = fake_worker(f"print({json.dumps(bad)!r})")
    resp = upload(client, FIXTURE.read_bytes())
    assert resp.status_code == 422
    assert rows(conn) == NOTHING


def test_a_crash_is_reported_as_a_stop():
    worker = WorkerReader(LIBDC_PATH, str(REPO_ROOT), command=fake_worker("import os; os.abort()"))
    with pytest.raises(ImportWorkerFailed, match="stopped") as failed:
        worker(FIXTURE, frozenset())
    assert failed.value.status == 422


def test_a_reader_that_runs_too_long_is_stopped():
    worker = WorkerReader(
        LIBDC_PATH,
        str(REPO_ROOT),
        timeout_s=1,
        command=fake_worker("import time; time.sleep(30)"),
    )
    began = time.monotonic()
    with pytest.raises(ImportWorkerFailed, match="too long"):
        worker(FIXTURE, frozenset())
    assert time.monotonic() - began < 10


def test_too_much_output_is_refused():
    """A well-formed answer, padded past the cap: refused for its size alone."""
    answer = json.dumps({"ok": True, "reading": {"dives": []}})
    worker = WorkerReader(
        LIBDC_PATH,
        str(REPO_ROOT),
        output_mb=1,
        command=fake_worker(f"import sys; sys.stdout.write(' ' * (3 << 20) + {answer!r})"),
    )
    with pytest.raises(ImportWorkerFailed, match="over 1 MB"):
        worker(FIXTURE, frozenset())


SAMPLE = [10, 1.5, 28.0, None, None, None, None, None, None]
NEW_DIVE = {
    "source_id": "1",
    "dive_number": 1,
    "outcome": "new",
    "location": "",
    "site": "",
    "buddy": "",
    "notes": "",
    "reason": "",
    "fingerprint": "00000001:00000001",
    "serial": "00000001",
    "log": "",
    "parsed": {
        "vendor": "Shearwater",
        "product": "Peregrine",
        "start_local": "2025-06-20T10:00:00",
        "duration_s": 60,
        "max_depth_m": 1.5,
        "avg_depth_m": 1.0,
        "min_temp_c": 28.0,
        "max_temp_c": 28.0,
        "surface_pressure_bar": 1.0,
        "dive_mode": "oc",
        "gases": [{"o2": 0.21, "he": 0.0}],
        "samples": [SAMPLE],
    },
}


def broken(path: str, value):
    """NEW_DIVE with the value at ``path`` (keys joined by '.') replaced."""
    dive = json.loads(json.dumps(NEW_DIVE))
    *parents, last = path.split(".")
    target = dive
    for key in parents:
        target = target[int(key)] if isinstance(target, list) else target[key]
    if isinstance(target, list):
        target[int(last)] = value
    else:
        target[last] = value
    return {"ok": True, "reading": {"dives": [dive]}}


@pytest.mark.parametrize(
    "answer",
    [
        "not json at all",
        json.dumps([]),
        json.dumps({"ok": True}),
        json.dumps(broken("outcome", "exploded")),
        json.dumps(broken("fingerprint", 5)),
        json.dumps(broken("dive_number", True)),
        json.dumps(broken("log", "not base64!")),
        json.dumps(broken("parsed.duration_s", "an hour")),
        json.dumps(broken("parsed.gases", [{"o2": "lots"}])),
        json.dumps(broken("parsed.samples", [[1, 2]])),
        json.dumps(broken("parsed.samples.0.0", 1.5)),
        json.dumps(broken("gps", [91, 0])),
        json.dumps(broken("gps", [12.5])),
        json.dumps({"ok": True, "reading": {"importer": "other", "dives": [NEW_DIVE]}}),
        json.dumps({"ok": False, "error": "something else", "message": "?"}),
    ],
    ids=[
        "not-json",
        "a-list",
        "no-reading",
        "unknown-outcome",
        "number-for-text",
        "bool-for-number",
        "bad-base64",
        "text-for-number",
        "bad-gas",
        "short-sample",
        "float-time",
        "gps-off-the-globe",
        "half-a-position",
        "unknown-importer",
        "unknown-error",
    ],
)
def test_a_malformed_answer_is_refused(answer):
    worker = WorkerReader(
        LIBDC_PATH,
        str(REPO_ROOT),
        command=fake_worker(f"import sys; sys.stdout.write({answer!r})"),
    )
    with pytest.raises(ImportWorkerFailed):
        worker(FIXTURE, frozenset())


def test_a_well_formed_answer_is_accepted():
    """The other side of the malformed cases: NEW_DIVE itself goes through."""
    answer = json.dumps({"ok": True, "reading": {"dives": [NEW_DIVE]}})
    worker = WorkerReader(LIBDC_PATH, str(REPO_ROOT), command=fake_worker(f"print({answer!r})"))
    (dive,) = worker(FIXTURE, frozenset()).dives
    assert dive.parsed.samples[0].depth_m == 1.5


def test_a_server_without_the_sandbox_answers_503():
    answer = {"ok": False, "error": "sandbox_unavailable", "message": "no seccomp"}
    worker = WorkerReader(
        LIBDC_PATH, str(REPO_ROOT), command=fake_worker(f"print({json.dumps(answer)!r})")
    )
    with pytest.raises(ImportWorkerFailed) as failed:
        worker(FIXTURE, frozenset())
    assert failed.value.status == 503


# --- what the reader is given ------------------------------------------------------------

REPORT_WHAT_I_GOT = """
import json, os, sys
request_fd = int(sys.argv[sys.argv.index("--request-fd") + 1])
with open(request_fd, "rb") as f:
    request = json.loads(f.read())
seen = {"env": dict(os.environ), "request": request, "argv": sys.argv[1:]}
print(json.dumps({"ok": False, "error": "failed", "message": json.dumps(seen)}))
"""


def test_the_reader_gets_no_secrets_and_no_database(app, monkeypatch):
    monkeypatch.setenv("AISSTREAM_API_KEY", "sekret-value")
    monkeypatch.setenv("COPERNICUSMARINE_SERVICE_PASSWORD", "another-sekret")
    worker = WorkerReader(LIBDC_PATH, str(REPO_ROOT), command=fake_worker(REPORT_WHAT_I_GOT))
    with pytest.raises(ImportWorkerFailed) as failed:
        worker(FIXTURE, frozenset({"95606608:69e3ce3f"}))
    seen = json.loads(failed.value.detail)
    # LC_CTYPE: Python's own locale coercion; __CF_USER_TEXT_ENCODING: macOS adds it.
    assert set(seen["env"]) <= {"PATH", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"}
    assert "sekret" not in failed.value.detail
    assert app.config["DATABASE"] not in failed.value.detail
    assert seen["request"]["known"] == ["95606608:69e3ce3f"]
    assert seen["request"]["name"] == FIXTURE.name


# --- the lock-down itself ---------------------------------------------------------------

LOCK_DOWN = """
import os, socket, subprocess
from thermocline.importers.sandbox import lock_down
lock_down(memory_mb={memory_mb})
try:
    {attempt}
except {refusal}:
    print("refused")
else:
    print("allowed")
"""


def after_lock_down(attempt: str, refusal="PermissionError", memory_mb=512) -> str:
    code = LOCK_DOWN.format(attempt=attempt, refusal=refusal, memory_mb=memory_mb)
    done = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60, check=False
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@linux_only
@pytest.mark.parametrize(
    "attempt",
    [
        "open('/etc/hostname').read()",
        "os.listdir('/')",
        "socket.socket()",
        "os.execv('/bin/true', ['true'])",
        "subprocess.run(['/bin/true'])",
    ],
    ids=["read-a-file", "list-a-folder", "open-a-socket", "exec", "run-a-program"],
)
def test_a_locked_down_process_cannot(attempt):
    assert after_lock_down(attempt) == "refused"


def test_a_locked_down_process_cannot_write_files(tmp_path):
    target = tmp_path / "written"
    attempt = f"with open({str(target)!r}, 'w') as f: f.write('x' * 10)"
    assert after_lock_down(attempt, refusal="OSError") == "refused"
    assert not target.exists() or target.stat().st_size == 0


@linux_only
def test_a_locked_down_process_has_a_memory_ceiling():
    attempt = "block = bytearray(512 * 2**20)"
    assert after_lock_down(attempt, refusal="MemoryError", memory_mb=256) == "refused"


# Where the kernel's syscall numbers are, per machine (linux-libc-dev; CI has it through
# build-essential). The numbers in sandbox.py were copied from these.
KERNEL_TABLES = {
    "aarch64": ["/usr/include/asm-generic/unistd.h"],
    "x86_64": ["/usr/include/x86_64-linux-gnu/asm/unistd_64.h", "/usr/include/asm/unistd_64.h"],
}


def kernel_table() -> dict[str, int] | None:
    for candidate in KERNEL_TABLES.get(platform.machine(), []):
        if Path(candidate).is_file():
            found: dict[str, int] = {}
            text = Path(candidate).read_text()
            for name, number in re.findall(r"#define __NR(?:3264)?_(\w+)\s+(\d+)", text):
                found.setdefault(name, int(number))
            return found
    return None


@linux_only
def test_the_filter_refuses_the_calls_it_names():
    """sandbox.SYSCALLS against this machine's kernel headers: a wrong number would refuse
    some other call, and a missing one would leave a refused call open."""
    kernel = kernel_table()
    if kernel is None:
        pytest.skip("no kernel headers here (linux-libc-dev)")
    mine = SYSCALLS[platform.machine()]
    assert {n: v for n, v in mine.items() if kernel.get(n) != v} == {}
    assert sorted(n for n in REFUSED if n in kernel and n not in mine) == []


# --- upload size ------------------------------------------------------------------------


def test_uploads_have_a_size_limit(app):
    assert 0 < (app.config["MAX_CONTENT_LENGTH"] or 0) <= 256 * 2**20


def test_an_upload_over_the_limit_is_413(app, client, conn):
    app.config["MAX_CONTENT_LENGTH"] = 4096
    resp = upload(client, b"x" * 10_000)
    assert resp.status_code == 413
    assert "too large" in resp.get_data(as_text=True)
    assert rows(conn) == NOTHING


def test_known_paths_stay_out_of_the_upload_name(tmp_path):
    """The reader is told the file's name, never the folder it was saved in."""
    worker = WorkerReader(LIBDC_PATH, str(REPO_ROOT), command=fake_worker(REPORT_WHAT_I_GOT))
    copy = tmp_path / "private-folder" / "export.db"
    copy.parent.mkdir()
    shutil.copy(FIXTURE, copy)
    with pytest.raises(ImportWorkerFailed) as failed:
        worker(copy, frozenset())
    assert "private-folder" not in failed.value.detail
    assert Path(json.loads(failed.value.detail)["request"]["name"]).name == "export.db"
