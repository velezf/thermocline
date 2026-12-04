"""scripts/build-libdc.sh, run for real against stub build tools (no network, no compiler).

The script is copied into a temporary repo root, so its own ``$ROOT/vendor`` paths land
there; ``git``, ``autoreconf`` and ``make`` are shims on PATH and ``configure`` is a stub
in the fake checkout. ``make install`` creates whichever library file the test asks for.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build-libdc.sh"

SHIMS = {
    "git": "#!/bin/sh\nexit 0\n",
    "autoreconf": "#!/bin/sh\nexit 0\n",
    # `make -jN` builds nothing; `make install` creates $FAKE_LIB under the configured prefix.
    "make": (
        "#!/bin/sh\n"
        'if [ "$1" = install ] && [ -n "$FAKE_LIB" ]; then\n'
        '  prefix="$(cat .prefix)"; mkdir -p "$prefix/lib"; : > "$prefix/lib/$FAKE_LIB"\n'
        "fi\nexit 0\n"
    ),
}
CONFIGURE = (
    "#!/bin/sh\n"
    'for a in "$@"; do case "$a" in --prefix=*) echo "${a#--prefix=}" > .prefix;; esac; done\n'
)


def run_script(tmp_path: Path, fake_lib: str | None) -> subprocess.CompletedProcess:
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPT, root / "scripts" / "build-libdc.sh")
    src = root / "vendor" / "libdc"
    (src / ".git").mkdir(parents=True)  # an existing checkout: no clone
    (src / "configure").write_text(CONFIGURE)
    (src / "configure").chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in SHIMS.items():
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FAKE_LIB": fake_lib or "",
    }
    # check=False: the tests assert on the exit status themselves.
    return subprocess.run(
        ["bash", str(root / "scripts" / "build-libdc.sh")],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize("lib", ["libdivecomputer.dylib", "libdivecomputer.so"])
def test_reports_the_built_library_and_exits_zero(tmp_path, lib):
    """macOS builds only the .dylib and Linux only the .so; either one is success."""
    r = run_script(tmp_path, lib)
    assert r.returncode == 0, r.stderr
    assert "libdivecomputer ready:" in r.stdout
    assert r.stdout.strip().endswith(f"/vendor/libdc-install/lib/{lib}")


def test_no_library_fails_with_a_message(tmp_path):
    r = run_script(tmp_path, None)
    assert r.returncode == 1
    assert "no libdivecomputer shared library" in r.stderr
