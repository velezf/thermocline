"""Site areas (ADR 0033): each site's country and area, filled from the nearest named site
or Nominatim, and set in bulk. Contract: docs/api.md "Dives, sites, settings"."""

import pytest
import requests
from test_api_geocode import FakeClock, FakeResponse, FakeSession

from thermocline.api.nominatim import EXTENSION_KEY, Nominatim


@pytest.fixture
def geocoder(app):
    """Network on, with a Nominatim client that answers from queued fake responses."""
    app.config["NETWORK_ENABLED"] = True

    def _install(*responses):
        session, clock = FakeSession(*responses), FakeClock()
        app.extensions[EXTENSION_KEY] = Nominatim(session, clock=clock, sleep=clock.sleep)
        return session

    return _install


# about 111 km per degree of latitude: 0.045 deg is ~5 km, 0.18 deg ~20 km
KEY_LARGO = {"lat": 25.0, "lon": -80.4}
BONAIRE_ADDRESS = {
    "suburb": "Den Tera",
    "town": "Kralendijk",
    "municipality": "Bonaire",
    "country": "Netherlands",
    "country_code": "nl",
}
TOWN_ADDRESS = {
    "town": "Key Largo",
    "county": "Monroe County",
    "state": "Florida",
    "country": "United States",
    "country_code": "us",
}
COUNTY_ADDRESS = {
    "county": "Monroe County",
    "state": "Florida",
    "country": "United States",
    "country_code": "us",
}
OFFSHORE_ADDRESS = {"country": "United States", "country_code": "us"}


def reverse(address):
    return FakeResponse({"place_id": 1, "address": address, "display_name": "somewhere"})


def create(client, **body):
    r = client.post("/api/sites", json={"name": "New", **KEY_LARGO, **body})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def named(make_site, lat=25.0, lon=-80.4, area="Key Largo", country="United States", **kw):
    return make_site(lat=lat, lon=lon, area=area, country=country, **kw)


def place_of(conn, site_id):
    return tuple(conn.execute("SELECT area, country FROM site WHERE id = ?", (site_id,)).fetchone())


# --- filling a new site ----------------------------------------------------------------


def test_a_site_with_nothing_to_go_by_has_blank_area_and_country(client):
    site = create(client)
    assert (site["area"], site["country"]) == ("", "")


def test_new_site_takes_the_area_of_the_nearest_named_site(client, make_site):
    named(make_site, name="Molasses Reef")
    named(make_site, name="Elsewhere", lat=25.3, area="Biscayne")  # ~33 km away
    site = create(client, lat=25.045)
    assert (site["area"], site["country"]) == ("Key Largo", "United States")


def test_a_named_site_farther_than_15_km_is_not_used(client, make_site):
    named(make_site)
    site = create(client, lat=25.18)  # ~20 km
    assert (site["area"], site["country"]) == ("", "")


def test_unnamed_neighbours_are_skipped(client, make_site):
    make_site(name="Unnamed", lat=25.01, lon=-80.4)  # closest, but no area
    named(make_site, lat=25.08)  # ~9 km
    assert create(client)["area"] == "Key Largo"


def test_explicit_area_and_country_are_kept(client, make_site):
    named(make_site)
    site = create(client, lat=25.01, area=" Upper Keys ", country="USA")
    assert (site["area"], site["country"]) == ("Upper Keys", "USA")


def test_geocoded_area_is_the_municipality_and_the_country_is_in_english(client, geocoder):
    session = geocoder(reverse(BONAIRE_ADDRESS))
    site = create(client, lat=12.16, lon=-68.29)
    assert (site["area"], site["country"]) == ("Bonaire", "Netherlands")
    (call,) = session.calls
    assert call["url"] == "https://nominatim.openstreetmap.org/reverse"
    assert call["params"]["accept-language"] == "en"


def test_geocoded_town_when_there_is_no_municipality(client, geocoder):
    geocoder(reverse(TOWN_ADDRESS))
    assert create(client)["area"] == "Key Largo"


def test_a_county_is_too_coarse_to_be_an_area(client, geocoder):
    geocoder(reverse(COUNTY_ADDRESS))
    site = create(client)
    assert (site["area"], site["country"]) == ("", "United States")


def test_offshore_gets_only_the_country(client, geocoder):
    geocoder(reverse(OFFSHORE_ADDRESS))
    site = create(client)
    assert (site["area"], site["country"]) == ("", "United States")


def test_open_ocean_gets_neither(client, geocoder):
    geocoder(FakeResponse({"error": "Unable to geocode"}))
    site = create(client, lat=30.0, lon=-45.0)
    assert (site["area"], site["country"]) == ("", "")


def test_a_site_is_created_even_when_the_geocoder_is_down(client, geocoder):
    geocoder(requests.ConnectionError("down"))
    site = create(client)
    assert (site["area"], site["country"]) == ("", "")


def test_a_named_neighbour_wins_over_the_geocoder(client, geocoder, make_site):
    session = geocoder()  # nothing queued: any request would fail the test
    named(make_site)
    assert create(client, lat=25.02)["area"] == "Key Largo"
    assert session.calls == []


def test_a_neighbour_without_a_country_still_gets_one_geocoded(client, geocoder, make_site):
    geocoder(reverse(OFFSHORE_ADDRESS))
    named(make_site, country="")
    site = create(client, lat=25.02)
    assert (site["area"], site["country"]) == ("Key Largo", "United States")


def test_a_new_site_made_while_placing_a_dive_is_filled_too(client, conn, make_site, make_dive):
    named(make_site)
    dive = make_dive()
    r = client.post(
        f"/api/dives/{dive}/site",
        json={"new_site": {"name": "French Reef", "lat": 25.03, "lon": -80.4}},
    )
    assert r.status_code == 200, r.get_json()
    assert place_of(conn, r.get_json()["site_id"]) == ("Key Largo", "United States")


# --- editing ---------------------------------------------------------------------------


def test_moving_a_site_far_refills_its_area(client, make_site):
    named(make_site, name="Salt Pier", lat=12.08, lon=-68.28, area="Bonaire", country="Netherlands")
    site = named(make_site, name="Test pin")
    r = client.patch(f"/api/sites/{site}", json={"lat": 12.1, "lon": -68.28})
    assert (r.get_json()["area"], r.get_json()["country"]) == ("Bonaire", "Netherlands")


def test_moving_a_site_a_little_keeps_its_area(client, make_site):
    site = named(make_site, area="My area")
    named(make_site, name="Other", lat=25.03, area="Other area")
    r = client.patch(f"/api/sites/{site}", json={"lat": 25.02})
    assert r.get_json()["area"] == "My area"


def test_patch_sets_area_and_country_trimmed(client, make_site):
    site = make_site()
    r = client.patch(
        f"/api/sites/{site}", json={"area": " Key Largo ", "country": " United States "}
    )
    assert (r.get_json()["area"], r.get_json()["country"]) == ("Key Largo", "United States")


@pytest.mark.parametrize("body", [{"area": 3}, {"country": None}, {"area": ["x"]}])
def test_area_and_country_must_be_strings(client, make_site, body):
    assert client.post("/api/sites", json={"name": "x", **KEY_LARGO, **body}).status_code == 400
    assert client.patch(f"/api/sites/{make_site()}", json=body).status_code == 400


# --- POST /api/sites/area --------------------------------------------------------------


def test_set_area_on_several_sites(client, conn, make_site):
    a, b, c = make_site(name="A"), make_site(name="B", country="USA"), make_site(name="C")
    r = client.post(
        "/api/sites/area",
        json={"site_ids": [a, b], "area": " Key Largo ", "country": "United States"},
    )
    assert r.status_code == 200 and r.get_json() == {"updated": 2}
    assert place_of(conn, a) == place_of(conn, b) == ("Key Largo", "United States")
    assert place_of(conn, c) == ("", "")


def test_set_area_without_a_country_keeps_each_site_s_country(client, conn, make_site):
    a, b = make_site(name="A", country="United States"), make_site(name="B")
    client.post("/api/sites/area", json={"site_ids": [a, b], "area": "Key Largo"})
    assert place_of(conn, a) == ("Key Largo", "United States")
    assert place_of(conn, b) == ("Key Largo", "")


def test_set_area_with_an_unknown_site_changes_nothing(client, conn, make_site):
    a = make_site()
    r = client.post("/api/sites/area", json={"site_ids": [a, 999], "area": "Key Largo"})
    assert r.status_code == 400 and r.get_json()["missing"] == [999]
    assert place_of(conn, a) == ("", "")


@pytest.mark.parametrize(
    "body",
    [
        {"site_ids": [], "area": "x"},
        {"site_ids": "1", "area": "x"},
        {"site_ids": [True], "area": "x"},
        {"site_ids": [1]},
        {"site_ids": [1], "area": 5},
        {"site_ids": [1], "area": "x", "country": 5},
        {"site_ids": [1], "area": "x", "colour": "blue"},
    ],
)
def test_set_area_rejects_bad_payloads(client, make_site, body):
    make_site()
    r = client.post("/api/sites/area", json=body)
    assert r.status_code == 400 and "error" in r.get_json()


# --- POST /api/sites/fill-areas --------------------------------------------------------


def test_fill_areas_fills_blanks_only_and_chains_through_neighbours(client, conn, make_site):
    a = named(make_site, name="A")
    b = make_site(name="B", lat=25.045, lon=-80.4)  # ~5 km from A
    c = make_site(name="C", lat=25.17, lon=-80.4)  # ~14 km from B, ~19 km from A
    d = make_site(name="D", lat=40.0, lon=-75.0, area="Mine")  # alone; country stays blank offline
    e = make_site(
        name="E", lat=24.8, lon=-80.4, area="Custom", country="Elsewhere"
    )  # complete, out of range
    r = client.post("/api/sites/fill-areas")
    assert r.status_code == 200
    body = r.get_json()
    assert [s["id"] for s in body["filled"]] == [b, c]
    assert body["filled"][0] == {
        "id": b,
        "name": "B",
        "area": "Key Largo",
        "country": "United States",
    }
    assert body["remaining"] == 1  # D still has no country
    assert place_of(conn, c) == ("Key Largo", "United States")
    assert place_of(conn, d) == ("Mine", "")
    assert place_of(conn, e) == ("Custom", "Elsewhere")
    assert place_of(conn, a) == ("Key Largo", "United States")


def test_fill_areas_asks_the_geocoder_when_online(client, conn, geocoder, make_site):
    geocoder(reverse(BONAIRE_ADDRESS))
    site = make_site(name="Salt Pier", lat=12.08, lon=-68.28)
    assert client.post("/api/sites/fill-areas").get_json()["remaining"] == 0
    assert place_of(conn, site) == ("Bonaire", "Netherlands")
