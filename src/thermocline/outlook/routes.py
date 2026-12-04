"""HTTP route for the dive outlook (contract: docs/api.md, "Dive outlook")."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify

from ..auth import current_owner
from ..db import get_db
from . import service

bp = Blueprint("outlook", __name__)


@bp.get("/api/outlook/sites/<int:site_id>")
def site_outlook(site_id: int):
    conn = get_db()
    site = conn.execute("SELECT id, lat, lon, kind FROM site WHERE id = ?", (site_id,)).fetchone()
    if site is None:
        return jsonify({"error": "site not found"}), 404
    if not current_app.config["NETWORK_ENABLED"]:
        return jsonify({"error": "network disabled"}), 503
    payload = service.outlook(current_app._get_current_object(), conn, site, current_owner())
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "private, max-age=600"
    return resp
