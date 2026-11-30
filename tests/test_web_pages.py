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
        "mounts": ["map", "layer-panel", "time-bar", "site-panel", "inbox-badge"],
    },
    "/inbox": {
        "entry": "js/map/inbox.js",
        "body_class": "page-inbox",
        "mounts": ["inbox-list", "picker-map", "place-search", "search-results"],
    },
}

IMPORT_RE = re.compile(r"""(?:import|export)\s[^;]*?from\s*["']([^"']+)["']|import\s*["']([^"']+)["']""")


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

