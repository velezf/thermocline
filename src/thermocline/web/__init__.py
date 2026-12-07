"""Pages: the home map ``/``, the site inbox ``/inbox`` and the public front page
``/welcome`` (docs/api.md, owner thermocline.web).

The map and inbox are thin shells; the browser modules in ``static/js/map/`` fetch everything
from the JSON APIs and hide any layer group whose endpoint is missing or disabled. The front
page is the one page anyone may read (ADR 0062): it is the same for everyone, reads nothing
stored, runs no script and loads nothing from another site.
"""

from __future__ import annotations

from flask import Blueprint, Flask, current_app, render_template

# Where the code is published; the front page links it.
SOURCE_URL = "https://github.com/velezf/thermocline"

# MapLibre GL JS from the CDN, pinned. v6 ships ES modules only; the page maps the bare
# specifier "maplibre-gl" to the CDN URL with an import map. Hashes are of the npm tarball
# files (unpkg serves them byte for byte); update all three together.
MAPLIBRE_VERSION = "6.20.0"
MAPLIBRE_BASE = f"https://unpkg.com/maplibre-gl@{MAPLIBRE_VERSION}/dist"
MAPLIBRE_JS_SRI = "sha384-DuR2y8bnIeEFo3Tp4r2J9SqN197QwqqBnSWgug70FtayOT+CtRKoHOrv2kU7KNI8"
MAPLIBRE_CSS_SRI = "sha384-S+OnE5M4U3Qc2nR0RgljGrVs06xqfRg8L7uFk/pOF5+sRuSDG4oKkqKZmFrx7w09"

# Keyless basemap tile templates, mirrored in static/js/map/basemaps.js (a test keeps them in
# step). Importable so other pages (e.g. the logbook mini map) share one pin and one URL.
# Terms: Esri basemaps need the attribution below ("Powered by Esri" + sources); GEBCO and
# Esri ocean data are not for navigation.
_ESRI = "https://services.arcgisonline.com/arcgis/rest/services"
# blankTile=false: missing (inland) tiles answer 404 instead of a "not yet available" image.
_NO_PLACEHOLDER = "?blankTile=false"
ESRI_OCEAN_BASE_TILES = (
    f"{_ESRI}/Ocean/World_Ocean_Base/MapServer/tile/{{z}}/{{y}}/{{x}}{_NO_PLACEHOLDER}"
)
ESRI_OCEAN_REFERENCE_TILES = (
    f"{_ESRI}/Ocean/World_Ocean_Reference/MapServer/tile/{{z}}/{{y}}/{{x}}{_NO_PLACEHOLDER}"
)
ESRI_WORLD_IMAGERY_TILES = (
    f"{_ESRI}/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}{_NO_PLACEHOLDER}"
)
# Over current imagery from z11 on the satellite basemap: the reefs current imagery lacks (ADR 0038).
ESRI_WORLD_IMAGERY_CLARITY_TILES = (
    "https://clarity.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/"
    f"{{z}}/{{y}}/{{x}}{_NO_PLACEHOLDER}"
)
# Under the ocean basemap, shown where its tiles are missing (inland past ~z10); from z11.
ESRI_WORLD_TOPO_TILES = f"{_ESRI}/World_Topo_Map/MapServer/tile/{{z}}/{{y}}/{{x}}{_NO_PLACEHOLDER}"
ESRI_WORLD_TOPO_ATTRIBUTION = (
    "Sources: Esri, HERE, Garmin, Intermap, USGS, NPS, © OpenStreetMap contributors, "
    "and the GIS User Community"
)
LAND_FALLBACK_MINZOOM = 10  # a map zoom: its 256-px tiles are z11, where ocean tiles stop
ESRI_OCEAN_MAXZOOM = 13  # worldwide ~z10, US coasts ~z13 (service LODs go to 16, sparsely)
ESRI_OCEAN_ATTRIBUTION = "Powered by Esri · Esri, Garmin, GEBCO, NOAA NGDC, and other contributors"
GEBCO_WMS_TILES = (
    "https://wms.gebco.net/mapserv?service=WMS&version=1.3.0&request=GetMap&layers=GEBCO_LATEST"
    "&styles=&format=image/png&crs=EPSG:3857&width=256&height=256&bbox={bbox-epsg-3857}"
)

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


@bp.get("/welcome")
def welcome_page():
    """The public front page. ``origin`` is where the app is served (thermocline.auth sets
    it): the page's own address, for search engines and link previews."""
    return render_template(
        "web/welcome.html", source_url=SOURCE_URL, origin=current_app.config["ORIGIN"]
    )


def init_app(app: Flask) -> None:
    app.register_blueprint(bp)
