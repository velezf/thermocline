"""The container image: how gunicorn serves the app and what goes into the image (ADR 0054).

Read from the files themselves, without Docker: ``gunicorn.conf.py`` is parsed by gunicorn's own
``Config`` (so a misspelt setting fails here, not silently in production), and
``.dockerignore`` is read as the allowlist it must be. ``scripts/smoke-image.sh`` checks a
built image for real; CI runs it.
"""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest
from gunicorn.config import Config

from thermocline import DEFAULT_PORT

ROOT = Path(__file__).resolve().parents[1]
GUNICORN_CONF = ROOT / "gunicorn.conf.py"
DOCKERIGNORE = ROOT / ".dockerignore"


@pytest.fixture
def conf() -> Config:
    """gunicorn.conf.py as gunicorn reads it."""
    assert GUNICORN_CONF.is_file(), "gunicorn.conf.py is missing"
    names = {k: v for k, v in runpy.run_path(str(GUNICORN_CONF)).items() if not k.startswith("_")}
    cfg = Config()
    unknown = sorted(k for k in names if k not in cfg.settings and k != "DEFAULT_PORT")
    assert not unknown, f"not gunicorn settings (misspelt?): {unknown}"
    for name, value in names.items():
        if name in cfg.settings:
            cfg.set(name, value)
    return cfg


def test_one_worker_so_one_aisstream_connection(conf):
    """The AIS relay is a thread in the process (ADR 0013); a second worker opens a second one."""
    assert conf.workers == 1


def test_threads_serve_requests_side_by_side(conf):
    """Each live-ships stream (server-sent events) holds a thread while it is open."""
    assert conf.threads >= 8
    assert conf.worker_class_str == "gthread"


def test_listens_on_the_default_port_on_every_interface(conf):
    """Inside a container, 127.0.0.1 is unreachable from Caddy; DEFAULT_PORT is the authority."""
    assert conf.bind == [f"0.0.0.0:{DEFAULT_PORT}"]


def test_requests_are_logged_to_the_container_log(conf):
    assert conf.accesslog == "-"


def test_the_app_is_built_in_the_worker_not_before_the_fork(conf):
    """Threads started before the fork do not survive it; the worker builds the app itself."""
    assert conf.preload_app is False
    assert conf.max_requests == 0, "a worker restart drops the aisstream connection"


def dockerignore_rules() -> list[str]:
    assert DOCKERIGNORE.is_file(), ".dockerignore is missing"
    lines = (line.strip() for line in DOCKERIGNORE.read_text().splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def test_the_image_starts_from_nothing():
    """An allowlist: a dive export or .env dropped in the repo stays out of the image."""
    assert dockerignore_rules()[0] == "*"


def test_only_the_app_and_its_build_inputs_go_in():
    """Adding anything to the image is a deliberate change to this list."""
    included = {rule[1:] for rule in dockerignore_rules() if rule.startswith("!")}
    assert included == {
        "src",
        "pyproject.toml",
        "uv.lock",
        "README.md",
        "LICENSE",
        "gunicorn.conf.py",
        "scripts/build-libdc.sh",
        # The server's side of a deploy, run from the image by the deploy document (ADR 0054).
        "deploy",
    }


def test_caches_inside_the_allowed_folders_stay_out():
    rules = dockerignore_rules()
    assert "**/__pycache__" in rules
    assert "**/.DS_Store" in rules
