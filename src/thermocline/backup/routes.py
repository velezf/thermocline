"""The Data page and the backup download (docs/api.md "Backups", ADR 0034).

The download is a backup made like any other (``make_backup``: online copy, then verified),
but in a temporary folder that is removed before the response goes out, so it never takes
a place in ``BACKUP_DIR``'s rotation.
"""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

from flask import Blueprint, Response, current_app, render_template, send_file

from ..db import get_db
from .core import BackupError, describe, list_backups, make_backup

bp = Blueprint("backup", __name__)

DOWNLOAD_LABEL = "export"
SQLITE_MIMETYPE = "application/vnd.sqlite3"  # IANA
KINDS = {
    "auto": "Daily",
    "manual": "flask backup",
    "pre-import": "Before an import",
    DOWNLOAD_LABEL: "Downloaded",
}


def _size(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{max(round(n / 1e3), 1)} KB"


@bp.get("/data/thermocline.sqlite3")
def download():
    cfg = current_app.config
    with tempfile.TemporaryDirectory(prefix="thermocline-export-") as tmp:
        try:
            path = make_backup(cfg["DATABASE"], tmp, label=DOWNLOAD_LABEL, keep=1)
        except BackupError as exc:
            current_app.logger.error("backup download failed: %s", exc)
            return Response(
                f"The backup failed its check, so nothing was downloaded: {exc}",
                status=500,
                mimetype="text/plain",
            )
        data, name = path.read_bytes(), path.name
    response = send_file(
        io.BytesIO(data), mimetype=SQLITE_MIMETYPE, as_attachment=True, download_name=name
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.get("/data")
def data_page():
    cfg = current_app.config
    db = get_db()
    totals = {
        f"{table}s": db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in ("dive", "site", "trip", "course")
    }
    # the logs of one combined dive count once (ADR 0051)
    totals["dives"] -= db.execute(
        "SELECT (SELECT count(*) FROM combination_dive) - (SELECT count(*) FROM combination)"
    ).fetchone()[0]
    backups = []
    for path in list_backups(cfg["BACKUP_DIR"]):
        info = describe(path)
        at = info["taken_at"]
        backups.append(
            {
                "when": f"{at.day} {at:%b %Y · %H:%M}",
                "kind": KINDS.get(info["label"], info["label"]),
                "size": _size(info["size"]),
            }
        )
    return render_template(
        "backup/data.html",
        totals=totals,
        db_size=_size(Path(cfg["DATABASE"]).stat().st_size),
        database=cfg["DATABASE"],
        backup_dir=cfg["BACKUP_DIR"],
        keep=cfg["BACKUP_KEEP"],
        backups=backups,
    )
