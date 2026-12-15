"""The import worker (ADR 0059): reads one export in a separate, locked-down process.

``sandbox.WorkerReader`` starts it as::

    python -I -B -X utf8 -m thermocline.importers.worker --request-fd N --upload-fd M

It reads the request (the file's name, the fingerprints already in the log, where
libdivecomputer is, its limits) and the upload from those descriptors, loads the library,
locks itself down (``sandbox.lock_down``), and only then reads the export. It writes one
JSON answer to stdout: ``{"ok": true, "reading": ...}``, or
``{"ok": false, "error": "not_an_export" | "libdc_unavailable" | "sandbox_unavailable" |
"failed", "message": ...}``.

Everything the reading needs is imported or done before the lock-down, which leaves the
worker unable to open a file.
"""

from __future__ import annotations

import argparse
import base64
import json
import sqlite3
import sys
import time

from .. import libdc
from . import reading, sandbox
from .errors import NotAnExport

REQUEST_LIMIT = 64 * 2**20


def _read_fd(fd: int, limit: int | None = None) -> bytes:
    with open(fd, "rb") as f:
        data = f.read() if limit is None else f.read(limit + 1)
    if limit is not None and len(data) > limit:
        raise ValueError(f"more than {limit} bytes on descriptor {fd}")
    return data


def _warm_up() -> None:
    """Do now what would otherwise open a file during the reading."""
    keep = libdc.SAMPLE_CALLBACK(lambda *_: None)  # libffi sets up its trampolines
    del keep
    time.localtime()  # the C library reads the time zone
    json.loads(json.dumps({"x": [1.5, None, "é"]}))
    base64.b64decode(base64.b64encode(b"x"), validate=True)
    sqlite3.connect(":memory:").close()
    b"x".decode("cp437")  # names in a .zip; Python loads the codec from a file


def _answer(answer: dict) -> int:
    sys.stdout.buffer.write(json.dumps(answer, separators=(",", ":")).encode())
    sys.stdout.buffer.flush()
    return 0


def _error(kind: str, message: str) -> int:
    return _answer({"ok": False, "error": kind, "message": message})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="thermocline.importers.worker")
    parser.add_argument("--request-fd", type=int, required=True)
    parser.add_argument("--upload-fd", type=int, required=True)
    args = parser.parse_args(argv)

    request = json.loads(_read_fd(args.request_fd, REQUEST_LIMIT))
    sandbox.limit_cpu(int(request["cpu_s"]))
    data = _read_fd(args.upload_fd)

    lib: libdc.LibDC | None = None
    missing: libdc.LibDCUnavailable | None = None
    try:
        lib = libdc.load(request["libdc_path"], request["repo_root"])
    except libdc.LibDCUnavailable as exc:
        missing = exc

    def load_libdc() -> libdc.LibDC:
        if lib is None:
            raise missing
        return lib

    _warm_up()
    try:
        sandbox.lock_down(int(request["memory_mb"]))
    except sandbox.SandboxUnavailable as exc:
        return _error("sandbox_unavailable", str(exc))

    try:
        found = reading.read_export_bytes(data, request["name"], request["known"], load_libdc)
    except NotAnExport as exc:
        return _error("not_an_export", str(exc))
    except libdc.LibDCUnavailable as exc:
        return _error("libdc_unavailable", str(exc))
    except Exception as exc:  # noqa: BLE001 - answered, never raised; the app logs it
        return _error("failed", f"{type(exc).__name__}: {exc}")
    return _answer({"ok": True, "reading": reading.reading_to_json(found)})


if __name__ == "__main__":
    sys.exit(main())
