"""The Data page and the "my data" download (docs/api.md "Backups", ADRs 0034, 0055).

The download is the signed-in account's own data (``make_personal_copy``: a verified backup
with everyone else's rows removed), made in a temporary folder that is removed before the
response goes out, so it never takes a place in ``BACKUP_DIR``'s rotation. Whole-database
backups, and where they and the database live, are shown to admins only (the operator).
"""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

from flask import Blueprint, Response, current_app, render_template, send_file

from ..auth import current_account, current_owner
from ..db import get_db
from .core import BackupError, describe, list_backups, make_personal_copy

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
            path = make_personal_copy(cfg["DATABASE"], tmp, current_owner(), label=DOWNLOAD_LABEL)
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
    owner = current_owner()
    admin = bool(current_account()["is_admin"])

    def count(sql: str) -> int:
        return db.execute(sql, (owner,)).fetchone()[0]

    totals = {
        "dives": count("SELECT count(*) FROM dive WHERE user_id = ?")
        # the logs of one combined dive count once (ADR 0051)
        - count(
            "SELECT (SELECT count(*) FROM combination_dive WHERE user_id = ?1)"
            " - (SELECT count(*) FROM combination WHERE user_id = ?1)"
        ),
        # your sites: created, dived or noted (ADR 0055)
        "sites": count(
            "SELECT count(*) FROM site WHERE created_by = ?1 "
            "OR id IN (SELECT site_id FROM dive WHERE user_id = ?1) "
            "OR id IN (SELECT site_id FROM site_note WHERE user_id = ?1)"
        ),
        "trips": count("SELECT count(*) FROM trip WHERE user_id = ?"),
        "courses": count("SELECT count(*) FROM course WHERE user_id = ?"),
    }
    backups = []
    for path in list_backups(cfg["BACKUP_DIR"]) if admin else []:
        info = describe(path)
        at = info["taken_at"]
        backups.append(
            {
                "when": f"{at.day} {at:%b %Y · %H:%M}",
                "kind": KINDS.get(info["label"], info["label"]),
                "size": _size(info["size"]),
            }
        )
    operator = (
        {
            "db_size": _size(Path(cfg["DATABASE"]).stat().st_size),
            "database": cfg["DATABASE"],
            "backup_dir": cfg["BACKUP_DIR"],
            "keep": cfg["BACKUP_KEEP"],
            "backups": backups,
        }
        if admin
        else None
    )
    return render_template("backup/data.html", totals=totals, operator=operator)
