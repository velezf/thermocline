"""Pages owned by thermocline.web: the home map `/` and the site inbox `/inbox`."""

import json
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "thermocline" / "static"

PAGES = {
    "/": {
        "entry": "js/map/home.js",
        "body_class": "page-map",
        "mounts": [
            "map",
            "layer-panel",
            "time-bar",
            "site-panel",
            "inbox-badge",
            "reef-controls",
            "ship-status",
            "toast",
            "open-windy",
        ],
    },
    "/inbox": {
        "entry": "js/map/inbox.js",
        "body_class": "page-inbox",
        "mounts": [
            "inbox-list",
            "picker-map",
            "place-search",
            "search-results",
            "inbox-title",
            "focus-back",
            "site-suggestions",
            "find-spots",
        ],
    },
}

IMPORT_RE = re.compile(
    r"""(?:import|export)\s[^;]*?from\s*["']([^"']+)["']|import\s*["']([^"']+)["']"""
)


def _html(client, path):
    resp = client.get(path)
    assert resp.status_code == 200, resp.status_code
    assert resp.mimetype == "text/html"
    return resp.get_data(as_text=True)


def _import_map(html):
    m = re.search(r'<script type="importmap">(.*?)</script>', html, re.DOTALL)
    assert m, "page has no import map"

    return json.loads(m.group(1))["imports"]


@pytest.mark.parametrize("path", PAGES)
def test_page_renders_inside_base_layout(client, path):
    html = _html(client, path)
    assert 'class="topbar"' in html  # base.html header
    assert "css/base.css" in html
    assert "css/map.css" in html
    assert f'class="{PAGES[path]["body_class"]}"' in html


@pytest.mark.parametrize("path", PAGES)
def test_page_has_its_mount_points(client, path):
    html = _html(client, path)
    for mount in PAGES[path]["mounts"]:
        assert f'id="{mount}"' in html, mount


@pytest.mark.parametrize("path", PAGES)
def test_page_loads_its_entry_module_after_the_import_map(client, path):
    html = _html(client, path)
    tag = f'<script type="module" src="/static/{PAGES[path]["entry"]}"></script>'
    assert tag in html
    assert html.index('type="importmap"') < html.index(tag)


@pytest.mark.parametrize("path", PAGES)
def test_maplibre_comes_from_a_cdn_at_a_pinned_version(client, path):
    html = _html(client, path)
    url = _import_map(html)["maplibre-gl"]
    m = re.fullmatch(r"https://unpkg\.com/maplibre-gl@(\d+\.\d+\.\d+)/dist/maplibre-gl\.mjs", url)
    assert m, url
    version = m.group(1)
    assert f"https://unpkg.com/maplibre-gl@{version}/dist/maplibre-gl.css" in html
    assert 'integrity="sha384-' in html


def _strip_comments(js):
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.DOTALL)
    return "\n".join(line for line in js.splitlines() if not line.lstrip().startswith("//"))


def _module_graph(entry):
    """Every static/ JS file reachable from entry through relative imports."""
    seen, todo, bare = set(), [STATIC / entry], set()
    while todo:
        path = todo.pop().resolve()
        if path in seen:
            continue
        assert path.is_file(), f"missing module {path}"
        seen.add(path)
        for a, b in IMPORT_RE.findall(_strip_comments(path.read_text())):
            spec = a or b
            if spec.startswith("."):
                todo.append(path.parent / spec)
            else:
                bare.add(spec)
    return seen, bare


@pytest.mark.parametrize("path", PAGES)
def test_every_module_the_page_imports_is_served(client, path):
    html = _html(client, path)
    modules, bare = _module_graph(PAGES[path]["entry"])
    assert len(modules) > 1
    assert bare <= set(_import_map(html)), bare
    for module in modules:
        rel = module.relative_to(STATIC.resolve()).as_posix()
        resp = client.get(f"/static/{rel}")
        assert resp.status_code == 200, rel
        resp.close()


def test_pages_render_with_an_empty_database(client, conn):
    assert conn.execute("SELECT COUNT(*) FROM dive").fetchone()[0] == 0
    for path in PAGES:
        _html(client, path)


def test_pages_render_with_dives_and_sites(client, make_site, make_dive):
    site = make_site(name="Molasses Reef")
    make_dive(site_id=site)
    make_dive()
    for path in PAGES:
        _html(client, path)


@pytest.mark.parametrize("path", PAGES)
def test_pages_are_get_only(client, path):
    assert client.post(path).status_code == 405


def test_map_stylesheet_uses_only_theme_variables():
    css = (STATIC / "css" / "map.css").read_text()
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", css)
    assert not re.findall(r"\brgba?\(|\bhsla?\(", css)


def test_map_deep_link_from_the_logbook_renders_the_map_page(client, make_site):
    site = make_site(name="Molasses Reef", lat=25.01, lon=-80.375)
    html = _html(client, f"/?site={site}&lat=25.01&lon=-80.375")
    assert '<script type="module" src="/static/js/map/home.js"></script>' in html
    assert 'id="site-panel"' in html


def test_home_module_handles_the_deep_link():
    modules, _ = _module_graph(PAGES["/"]["entry"])
    assert (STATIC / "js" / "map" / "deeplink.js").resolve() in modules
    assert "parseDeepLink(" in (STATIC / "js" / "map" / "home.js").read_text()


def test_maplibre_pin_and_basemap_tiles_are_python_constants_matching_the_js():
    from thermocline import web

    assert re.fullmatch(r"\d+\.\d+\.\d+", web.MAPLIBRE_VERSION)
    assert web.MAPLIBRE_BASE == f"https://unpkg.com/maplibre-gl@{web.MAPLIBRE_VERSION}/dist"
    js = (STATIC / "js" / "map" / "basemaps.js").read_text()
    for name in (
        "ESRI_OCEAN_BASE_TILES",
        "ESRI_OCEAN_REFERENCE_TILES",
        "ESRI_WORLD_IMAGERY_TILES",
        "ESRI_WORLD_IMAGERY_CLARITY_TILES",
        "ESRI_WORLD_TOPO_TILES",
        "GEBCO_WMS_TILES",
    ):
        url = getattr(web, name)
        assert url.startswith("https://"), name
        assert f'"{url}"' in js, f"{name} differs from basemaps.js"
    assert web.ESRI_OCEAN_BASE_TILES.endswith(
        "/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}?blankTile=false"
    )  # inland gaps answer 404, not a placeholder image (the logbook mini map uses it too)
    assert web.ESRI_OCEAN_REFERENCE_TILES.endswith("?blankTile=false")
    assert web.ESRI_WORLD_TOPO_TILES.endswith(
        "/World_Topo_Map/MapServer/tile/{z}/{y}/{x}?blankTile=false"
    )
    assert web.ESRI_WORLD_IMAGERY_TILES.endswith("?blankTile=false")  # no "not yet available"
    assert web.ESRI_WORLD_IMAGERY_CLARITY_TILES.startswith("https://clarity.maptiles.arcgis.com/")
    assert "Esri" in web.ESRI_OCEAN_ATTRIBUTION


def test_every_layer_section_has_a_toggle_for_its_body(client):
    html = _html(client, "/")
    sections = re.findall(
        r'<section class="layer-group" data-group="(\w+)"[^>]*>(.*?)</section>', html, re.DOTALL
    )
    assert [name for name, _ in sections] == [
        "basemap",
        "ocean",
        "reefs",
        "places",
        "ships",
        "dives",
    ]
    for name, body in sections:
        toggle = re.search(
            r'<h3><button type="button" class="group-toggle" aria-expanded="true" aria-controls="([\w-]+)">',
            body,
        )
        assert toggle, f"{name}: no toggle button in its heading"
        assert f'id="{toggle.group(1)}"' in body, (
            f"{name}: the toggle controls nothing in its section"
        )


def test_the_logbook_mini_map_fills_ocean_gaps_from_the_same_zoom_as_the_map():
    from thermocline import web

    js = (STATIC / "js" / "map" / "basemaps.js").read_text()
    block = js[js.index("export const OCEAN_LAND = {") :]
    block = block[: block.index("};")]
    assert f"minzoom: {web.LAND_FALLBACK_MINZOOM}," in block
