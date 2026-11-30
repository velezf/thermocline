"""Pages: the home map ``/`` and the site inbox ``/inbox`` (docs/api.md, owner thermocline.web).

The pages are thin shells; the browser modules in ``static/js/map/`` fetch everything from
the JSON APIs and hide any layer group whose endpoint is missing or disabled.
"""

from __future__ import annotations

from flask import Blueprint, Flask, render_template

# MapLibre GL JS from the CDN, pinned. v6 ships ES modules only; the page maps the bare
# specifier "maplibre-gl" to the CDN URL with an import map. Hashes are of the npm tarball
# files (unpkg serves them byte for byte); update all three together.
MAPLIBRE_VERSION = "6.20.0"
MAPLIBRE_BASE = f"https://unpkg.com/maplibre-gl@{MAPLIBRE_VERSION}/dist"
MAPLIBRE_JS_SRI = "sha384-DuR2y8bnIeEFo3Tp4r2J9SqN197QwqqBnSWgug70FtayOT+CtRKoHOrv2kU7KNI8"
MAPLIBRE_CSS_SRI = "sha384-S+OnE5M4U3Qc2nR0RgljGrVs06xqfRg8L7uFk/pOF5+sRuSDG4oKkqKZmFrx7w09"

bp = Blueprint("web", __name__)


@bp.app_context_processor
def _maplibre():
    return {
        "maplibre": {
            "version": MAPLIBRE_VERSION,
            "js": f"{MAPLIBRE_BASE}/maplibre-gl.mjs",
            "css": f"{MAPLIBRE_BASE}/maplibre-gl.css",
            "js_sri": MAPLIBRE_JS_SRI,
            "css_sri": MAPLIBRE_CSS_SRI,
        }
    }


@bp.get("/")
def map_page():
    return render_template("web/map.html")


@bp.get("/inbox")
def inbox_page():
    return render_template("web/inbox.html")


def init_app(app: Flask) -> None:
    app.register_blueprint(bp)
