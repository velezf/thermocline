"""scripts/serve.sh and scripts/stop.sh: start and stop the dev server in the background.

Local sockets only (no network): stand-in processes listen on free ports, one with the dev
server's command line (``flask --app thermocline run``) and one without, so the real app and
its database are never started here.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from thermocline import DEFAULT_PORT

ROOT = Path(__file__).resolve().parents[1]
SERVE = ROOT / "scripts" / "serve.sh"
STOP = ROOT / "scripts" / "stop.sh"
pytestmark = pytest.mark.skipif(
    shutil.which("lsof") is None, reason="the scripts find the server's process with lsof"
)
LISTENER = (
    "import socket, time; s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen(); "
    "print(s.getsockname()[1], flush=True); time.sleep(120)"
)
LOOKS_LIKE_THE_SERVER = ("flask", "--app", "thermocline", "run")


@contextmanager
def listening(*words):
    """A process listening on a free port, with ``words`` on its command line."""
    proc = subprocess.Popen(
        [sys.executable, "-c", LISTENER, *words], stdout=subprocess.PIPE, text=True
    )
    try:
        yield proc, int(proc.stdout.readline())
    finally:
        proc.kill()
        proc.wait()


def run(script, *args, env=None):
    return subprocess.run(
        ["bash", str(script), *map(str, args)],
        env={**os.environ, **(env or {})},
        check=False,  # the tests read returncode
        capture_output=True,
        text=True,
        timeout=60,
        cwd=ROOT,
    )


def test_both_scripts_are_executable_and_name_the_default_port():
    for script in (SERVE, STOP):
        assert script.stat().st_mode & 0o111, script.name
        out = run(script, "--help")
        assert out.returncode == 0 and f"port {DEFAULT_PORT}" in out.stdout, script.name


def test_serve_leaves_a_running_server_alone_and_says_where_it_is():
    with listening(*LOOKS_LIKE_THE_SERVER) as (proc, port):
        out = run(SERVE, port)
        assert out.returncode == 0, out.stderr
        # localhost, not 127.0.0.1: passkeys are tied to a name (ADR 0056)
        assert "already running" in out.stdout and f"http://localhost:{port}/" in out.stdout
        assert proc.poll() is None


def test_serve_will_not_start_on_a_port_another_program_holds():
    with listening() as (proc, port):
        out = run(SERVE, port)
        assert out.returncode == 1 and "another program" in out.stderr
        assert proc.poll() is None


def test_stop_stops_the_server_on_its_port():
    with listening(*LOOKS_LIKE_THE_SERVER) as (proc, port):
        out = run(STOP, port)
        assert out.returncode == 0, out.stderr
        assert "stopped" in out.stdout
        proc.wait(timeout=5)  # it really exited


def test_a_narrow_terminal_does_not_hide_the_server():
    """Linux's ps cuts each line to the terminal's width (COLUMNS; 80 on GitHub's runners), and
    the server's words come last on a long command line. Both scripts must still see them."""
    with listening(*LOOKS_LIKE_THE_SERVER) as (proc, port):
        out = run(SERVE, port, env={"COLUMNS": "40"})
        assert out.returncode == 0 and "already running" in out.stdout, out.stderr
        out = run(STOP, port, env={"COLUMNS": "40"})
        assert out.returncode == 0 and "stopped" in out.stdout, out.stderr
        proc.wait(timeout=5)  # it really exited


def test_stop_leaves_another_program_alone():
    # The check reads that one process's command line, never a pattern over every process
    # (pkill -f matches itself; ~/code/CLAUDE.md "a check that looked like it was checking").
    with listening("not", "the", "server") as (proc, port):
        out = run(STOP, port)
        assert out.returncode == 1 and "another program" in out.stderr
        assert proc.poll() is None


def test_stop_with_nothing_running_says_so():
    with listening() as (_, port):
        pass  # a port that was free a moment ago
    out = run(STOP, port)
    assert out.returncode == 0 and "not running" in out.stdout
