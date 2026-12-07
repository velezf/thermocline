"""The public front page (ADR 0062): what someone who is not signed in sees first.

Owned by thermocline.web at ``/welcome``. The sign-in gate (thermocline.auth) sends a
signed-out request for the home address there, where it used to send it to the sign-in form.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from thermocline import web
from thermocline.auth import PUBLIC_ENDPOINTS

SRC = Path(__file__).resolve().parents[1] / "src" / "thermocline"
STYLESHEET = SRC / "static" / "css" / "welcome.css"
TEMPLATE = SRC / "templates" / "web" / "welcome.html"
# Everything a tag can make the browser fetch: (the tag, its address).
FETCHED = re.compile(
    r"<((?:script|link|img|source|iframe|video|audio|object|embed|use|image)\b[^>]*?)"
    r"\b(?:src|href|data|poster)=\"([^\"]+)\""
)


@pytest.fixture
def signed_out(app):
    app.config["LOCAL_ACCOUNT"] = None
    return app


def _page(client) -> str:
    response = client.get("/welcome")
    assert response.status_code == 200 and response.mimetype == "text/html"
    return response.get_data(as_text=True)


# ------------------------------------------------------------------ who gets it, and where


def test_the_front_page_is_public(signed_out, client):
    assert "web.welcome_page" in PUBLIC_ENDPOINTS
    page = _page(client)
    assert page.count("<h1") == 1
    assert 'href="/signin"' in page  # how someone with an account gets in


def test_signed_out_the_home_address_goes_to_the_front_page(signed_out, client):
    r = client.get("/")
    assert r.status_code == 302
    target = urlsplit(r.headers["Location"])
    assert (target.path, target.query) == ("/welcome", "")


def test_a_signed_out_link_into_the_map_still_signs_in_and_comes_back(signed_out, client):
    """The logbook's link to a site on the map: its query must survive signing in."""
    r = client.get("/?site=3&lat=25.01&lon=-80.375")
    assert r.status_code == 302
    target = urlsplit(r.headers["Location"])
    assert target.path == "/signin"
    assert parse_qs(target.query) == {"next": ["/?site=3&lat=25.01&lon=-80.375"]}


def test_signed_out_every_other_page_still_goes_to_sign_in(signed_out, client):
    for path in ("/inbox", "/logbook", "/trips", "/import", "/account"):
        r = client.get(path)
        assert r.status_code == 302 and urlsplit(r.headers["Location"]).path == "/signin", path


def test_signed_in_the_home_address_is_still_the_map(client):
    r = client.get("/")
    assert r.status_code == 200 and 'id="map"' in r.get_data(as_text=True)


def test_signed_in_the_front_page_offers_the_map_instead_of_sign_in(client):
    page = _page(client)
    assert 'href="/signin"' not in page
    assert re.search(r'<a[^>]+href="/"[^>]*>\s*Open your map', page)


def test_the_front_page_is_get_only(client):
    assert client.post("/welcome").status_code == 405


# ------------------------------------------------------------------------- what it says


def test_it_says_accounts_are_by_invitation_and_links_the_source(signed_out, client):
    page = _page(client)
    assert "by invitation" in page.lower()
    assert web.SOURCE_URL == "https://github.com/velezf/thermocline"
    assert f'href="{web.SOURCE_URL}"' in page


def test_it_leaves_out_the_app_s_own_navigation(signed_out, client):
    """Map, Inbox, Logbook, Trips and Import would each only bounce a visitor to sign-in."""
    page = _page(client)
    for path in ("/inbox", "/logbook", "/trips", "/import"):
        assert f'href="{path}"' not in page, path


def test_every_link_inside_the_page_leads_to_a_section_it_has(signed_out, client):
    page = _page(client)
    anchors = set(re.findall(r'href="#([^"]+)"', page))
    assert anchors, "the page links its own sections"
    ids = set(re.findall(r'\bid="([^"]+)"', page))
    assert anchors <= ids, anchors - ids


def test_it_describes_itself_to_search_engines_and_link_previews(signed_out, client):
    page = _page(client)
    assert re.search(r'<meta name="description" content="[^"]{50,200}">', page)
    # ORIGIN is http://localhost:8787 in tests (tests/conftest.py).
    assert '<link rel="canonical" href="http://localhost:8787/welcome">' in page
    assert '<meta property="og:url" content="http://localhost:8787/welcome">' in page
    assert re.search(r'<meta property="og:title" content="[^"]+">', page)


# ------------------------------------------------------------- what it makes a browser do


def test_it_loads_nothing_from_another_site_and_runs_no_script(signed_out, client):
    """No fonts, scripts, styles, pictures or map tiles from elsewhere: opening the page
    tells no third party, and it shows the same with scripts switched off."""
    page = _page(client)
    # rel="canonical" names the page's own address; a browser does not fetch it.
    fetched = [url for tag, url in FETCHED.findall(page) if 'rel="canonical"' not in tag]
    assert any(url.endswith("css/welcome.css") for url in fetched)
    assert all(url.startswith(("/", "#")) and not url.startswith("//") for url in fetched), fetched
    assert "<script" not in page
    # No fetch from an inline style either; url(#...) points at a gradient inside the page.
    assert not re.search(r"url\((?!#)", page) and "@import" not in page


def test_its_stylesheet_uses_only_theme_variables_and_fetches_nothing():
    css = re.sub(r"/\*.*?\*/", "", STYLESHEET.read_text(), flags=re.DOTALL)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", css)
    assert not re.findall(r"\brgba?\(|\bhsla?\(", css)
    assert "@import" not in css and "url(" not in css


def test_its_drawings_take_their_colours_from_the_theme_too():
    """The pictures are inline SVG: they are coloured by the stylesheet's classes, never by a
    colour written into the markup."""
    template = TEMPLATE.read_text()
    assert "<svg" in template
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", re.sub(r'href="#[^"]*"', "", template))
    assert not re.findall(r"\brgba?\(|\bhsla?\(", template)


def test_its_drawings_have_a_name_for_screen_readers_and_no_hover_tooltip(signed_out, client):
    """A browser shows an SVG's <title> as a tooltip over the drawing; aria-label names it
    without one."""
    page = _page(client)
    pictures = [tag for tag in re.findall(r"<svg\b[^>]*>", page) if 'role="img"' in tag]
    assert len(pictures) == 2
    assert all(re.search(r'aria-label="[^"]{20,}"', tag) for tag in pictures), pictures
    assert "<title" not in page.split("</head>", 1)[1]


def test_nothing_on_it_comes_from_the_database(signed_out, client, make_site, make_dive):
    """A public page: no account's dives or sites can reach it."""
    before = _page(client)
    make_dive(site_id=make_site(name="Zzyzx Secret Reef"), title="Zzyzx secret dive")
    after = _page(client)
    assert before == after and "Zzyzx" not in after
