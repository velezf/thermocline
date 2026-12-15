"""Real Garmin files, read from a local folder and never committed (ADR 0064).

THERMOCLINE_FIT_DIR=<folder of .fit dives> uv run pytest tests/test_import_garmin_real.py
"""

import os
from pathlib import Path

import pytest
from test_import_service import needs_libdc, reader

FOLDER = os.environ.get("THERMOCLINE_FIT_DIR")
FILES = sorted(Path(FOLDER).glob("*.fit")) if FOLDER else []


@needs_libdc
@pytest.mark.skipif(not FOLDER, reason="THERMOCLINE_FIT_DIR is not set")
def test_every_real_dive_imports_once(conn):
    from thermocline.importers.service import import_dives

    assert FILES, f"no .fit files in {FOLDER}"
    for path in FILES:
        result = import_dives(conn, path, owner=1, read=reader())
        assert (result.added, result.skipped) == (1, []), path.name
        again = import_dives(conn, path, owner=1, read=reader())
        assert (again.added, again.already) == (0, 1), path.name
    for d in conn.execute("SELECT * FROM dive").fetchall():
        samples = conn.execute(
            "SELECT t_s, depth_m FROM sample WHERE dive_id = ? ORDER BY t_s", (d["id"],)
        ).fetchall()
        assert max(s["depth_m"] for s in samples) == pytest.approx(d["max_depth_m"], abs=0.2)
        assert 0 < d["duration_s"] <= samples[-1]["t_s"] + 60
        assert d["computer_vendor"] == "Garmin" and not d["computer_model"].startswith("unknown")
