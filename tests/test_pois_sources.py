"""POI source clients (OSM Overpass, NOAA ENC Direct, Wikidata) against fixtures.

Fixture provenance is listed in .claude/agent-notes/pois.md: the NOAA files were
recorded live; the Overpass and Wikidata files are handwritten to the documented formats.
"""

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import requests

from thermocline.pois import noaa, osm, wikidata
from thermocline.pois.bbox import BboxError
from thermocline.pois.http import USER_AGENT, SourceError

FIXTURES = Path(__file__).parent / "fixtures" / "pois"
KEY_LARGO = (-80.45, 24.95, -80.25, 25.15)


def load(name):
    return json.loads((FIXTURES / name).read_text())


def response(status=200, body=None, url="https://example.invalid/"):
    resp = requests.Response()
    resp.status_code = status
    resp.url = url
    if isinstance(body, (dict, list)):
        resp._content = json.dumps(body).encode()
    else:
        resp._content = (body or "").encode()
    return resp


class FakeSession:
    """Stands in for requests.Session; ``route(method, url, kw)`` returns a Response."""

    def __init__(self, route):
        self.route = route
        self.calls = []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        result = self.route(method, url, kw)
        if isinstance(result, Exception):
            raise result
        return result


def by_kind(records, kind):
    return [r for r in records if r["kind"] == kind]


# ---------------------------------------------------------------- OSM / Overpass


def test_osm_query_covers_divespots_and_dive_shops_with_out_center():
    q = osm.build_query(KEY_LARGO)
    bbox = "(24.95,-80.45,25.15,-80.25)"  # Overpass order: south, west, north, east
    assert f'nwr["sport"="scuba_diving"]{bbox}' in q
    assert f'nwr["amenity"="dive_centre"]{bbox}' in q
    assert f'nwr["shop"="scuba_diving"]{bbox}' in q
    assert "out center" in q
    assert "[out:json]" in q


def test_osm_parse_maps_kinds_names_depths_and_urls():
    records = {r["source_ref"]: r for r in osm.parse(load("overpass_keylargo.json"))}

    # Club and an untagged training pool are not dive spots or shops.
    assert set(records) == {
        "node/1000000001",
        "node/1000000002",
        "way/200000003",
        "relation/30000004",
        "node/1000000005",
        "way/200000006",
    }
    wreck = records["node/1000000001"]
    assert wreck == {
        "kind": "wreck",
        "name": "Spiegel Grove",
        "lat": 25.0661,
        "lon": -80.3122,
        "depth_m": pytest.approx(39.624),  # 130 ft
        "description": "Landing ship dock scuttled in 2002",
        "url": "https://www.openstreetmap.org/node/1000000001",
        "source": "osm",
        "source_ref": "node/1000000001",
    }
    assert records["node/1000000002"]["kind"] == "divespot"
    assert records["node/1000000002"]["depth_m"] == 12.0
    # Way: position from "center"; depth falls back to scuba_diving:depth.
    way = records["way/200000003"]
    assert (way["lat"], way["lon"], way["name"], way["depth_m"]) == (25.095, -80.33, None, 8.0)
    assert way["url"] == "https://www.openstreetmap.org/way/200000003"
    rel = records["relation/30000004"]
    assert (rel["name"], rel["depth_m"], rel["kind"]) == ("Ledge Garden", 21.0, "divespot")
    assert records["node/1000000005"]["kind"] == "dive_shop"
    assert "https://example.com/reefdivers" in records["node/1000000005"]["description"]
    assert records["way/200000006"]["kind"] == "dive_shop"


@pytest.mark.parametrize(
    ("raw", "metres"),
    [
        ("30", 30.0),
        ("30 m", 30.0),
        ("18.5m", 18.5),
        ("100 ft", 30.48),
        ("60'", 18.288),
        ("deep", None),
        ("", None),
        ("12;40", 12.0),
    ],
)
def test_osm_depth_parsing(raw, metres):
    got = osm.parse_depth(raw)
    assert got == (pytest.approx(metres) if metres is not None else None)


def test_osm_fetch_posts_query_with_user_agent():
    session = FakeSession(lambda m, u, kw: response(200, load("overpass_keylargo.json")))

    records = osm.fetch(KEY_LARGO, session)

    assert len(records) == 6
    method, url, kw = session.calls[0]
    assert (method, url) == ("POST", osm.OVERPASS_URL)
    assert "out center" in kw["data"]["data"]
    assert kw["headers"]["User-Agent"] == USER_AGENT
    assert kw["timeout"]


def test_osm_fetch_rejects_large_bbox_without_calling():
    session = FakeSession(lambda m, u, kw: pytest.fail("should not call Overpass"))
    with pytest.raises(BboxError):
        osm.fetch((-82.0, 24.0, -77.0, 26.0), session)


def test_osm_runtime_error_remark_is_a_source_error():
    session = FakeSession(lambda m, u, kw: response(200, load("overpass_runtime_error.json")))
    with pytest.raises(SourceError, match="timed out"):
        osm.fetch(KEY_LARGO, session)


def test_osm_http_error_is_a_source_error():
    session = FakeSession(lambda m, u, kw: response(429, "<html>Too Many Requests</html>"))
    with pytest.raises(SourceError, match="429"):
        osm.fetch(KEY_LARGO, session)


def test_connection_error_is_a_source_error():
    session = FakeSession(lambda m, u, kw: requests.ConnectionError("no route"))
    with pytest.raises(SourceError, match="no route"):
        osm.fetch(KEY_LARGO, session)


# ---------------------------------------------------------------- NOAA ENC Direct


def noaa_router(overrides=None):
    """Serve recorded ENC Direct pages by service/layer and resultOffset."""
    pages = {
        ("enc_approach", "39", "0"): "noaa_approach_wreck_p0.json",
        ("enc_approach", "39", "3"): "noaa_approach_wreck_p1.json",
        ("enc_approach", "39", "6"): "noaa_approach_wreck_p2.json",
        ("enc_approach", "36", "0"): "noaa_approach_obstruction_p0.json",
        ("enc_approach", "36", "3"): "noaa_approach_obstruction_p1.json",
        ("enc_approach", "36", "6"): "noaa_approach_obstruction_p2.json",
        ("enc_coastal", "33", "0"): "noaa_coastal_wreck_keys.json",
        ("enc_coastal", "30", "0"): "noaa_coastal_obstruction_keys.json",
        **(overrides or {}),
    }

    def route(method, url, kw):
        parts = urlsplit(url).path.split("/")
        service, layer = parts[-4], parts[-2]
        offset = str(kw["params"]["resultOffset"])
        return response(200, load(pages[(service, layer, offset)]), url=url)

    return route


def test_noaa_parse_named_wreck_fields():
    records = noaa.parse(load("noaa_coastal_wreck_named_ak.json"), "wreck")

    vigilant = next(r for r in records if r["name"] == "M/V Vigilant")
    assert vigilant["kind"] == "wreck"
    assert (vigilant["lat"], vigilant["lon"]) == (59.16334999999998, -151.5650222)
    assert vigilant["depth_m"] is None
    assert vigilant["source"] == "noaa"
    # Truncated S-57 category text is expanded; INFORM and chart cell are kept.
    assert "wreck showing any portion of hull or superstructure" in vigilant["description"].lower()
    assert "58ft F/V" in vigilant["description"]
    assert "US3AK12M" in vigilant["description"]
    assert vigilant["source_ref"] == "wreck:59.16335,-151.56502"


def test_noaa_parse_depth_is_valsou_metres():
    records = noaa.parse(load("noaa_coastal_wreck_keys.json"), "wreck")
    assert [r["depth_m"] for r in records] == [pytest.approx(18.2)] * 2
    assert all(r["name"] is None for r in records)


def test_noaa_fetch_pages_all_layers_and_merges_duplicate_charting():
    session = FakeSession(noaa_router())

    records = noaa.fetch(KEY_LARGO, session, page_size=3)

    # Paging: offsets 0, 3, 6 on each approach layer; one page on each coastal layer.
    offsets = sorted(
        (
            urlsplit(u).path.split("/")[-4],
            urlsplit(u).path.split("/")[-2],
            kw["params"]["resultOffset"],
        )
        for _, u, kw in session.calls
    )
    assert offsets == [
        ("enc_approach", "36", 0),
        ("enc_approach", "36", 3),
        ("enc_approach", "36", 6),
        ("enc_approach", "39", 0),
        ("enc_approach", "39", 3),
        ("enc_approach", "39", 6),
        ("enc_coastal", "30", 0),
        ("enc_coastal", "33", 0),
    ]
    _, _, kw = session.calls[0]
    params = kw["params"]
    assert params["geometry"] == "-80.45,24.95,-80.25,25.15"
    assert params["geometryType"] == "esriGeometryEnvelope"
    assert params["inSR"] == params["outSR"] == 4326
    assert params["f"] == "json"
    assert params["resultRecordCount"] == 3
    assert kw["headers"]["User-Agent"] == USER_AGENT

    # 9 approach wrecks + 2 coastal charting of Spiegel Grove (same spot as an approach
    # wreck, within metres) -> the coastal duplicates merge into the approach record.
    wrecks = by_kind(records, "wreck")
    assert len(wrecks) == 9
    spiegel = [r for r in wrecks if abs(r["lat"] - 25.0662) < 0.001]
    assert len(spiegel) == 1 and spiegel[0]["depth_m"] == pytest.approx(19.2)
    assert len(by_kind(records, "obstruction")) == 7
    assert len({r["source_ref"] for r in records}) == len(records)


def test_noaa_arcgis_error_body_is_a_source_error():
    session = FakeSession(noaa_router({("enc_approach", "39", "0"): "noaa_error_400.json"}))
    with pytest.raises(SourceError, match="Invalid or missing input parameters"):
        noaa.fetch(KEY_LARGO, session, page_size=3)


def test_noaa_rejects_antimeridian_bbox():
    session = FakeSession(lambda m, u, kw: pytest.fail("should not call NOAA"))
    with pytest.raises(BboxError):
        noaa.fetch((179.0, -18.0, -179.0, -16.0), session)


# ---------------------------------------------------------------- Wikidata


def test_wikidata_query_uses_box_service_and_shipwreck_subclasses():
    q = wikidata.build_query(KEY_LARGO)
    assert "wikibase:box" in q
    assert 'wikibase:cornerSouthWest "Point(-80.45 24.95)"^^geo:wktLiteral' in q
    assert 'wikibase:cornerNorthEast "Point(-80.25 25.15)"^^geo:wktLiteral' in q
    assert "wdt:P31/wdt:P279* wd:Q852190" in q


def test_wikidata_parse_groups_rows_by_item():
    records = {r["source_ref"]: r for r in wikidata.parse(load("wikidata_keylargo.json"))}

    assert set(records) == {"Q90000001", "Q90000002", "Q90000003"}
    sg = records["Q90000001"]
    assert sg["kind"] == "wreck"
    assert sg["source"] == "wikidata"
    assert sg["name"] == "USS Spiegel Grove"
    assert (sg["lat"], sg["lon"]) == (25.0667, -80.3117)
    assert sg["depth_m"] == pytest.approx(39.6)
    assert sg["url"] == "https://www.wikidata.org/wiki/Q90000001"
    assert "Thomaston-class dock landing ship" in sg["description"]
    assert "https://en.wikipedia.org/wiki/USS_Spiegel_Grove" in sg["description"]
    assert "Spiegel%20Grove.jpg" in sg["description"]
    assert records["Q90000002"]["description"] == ""
    # The label service falls back to the Q-id when there is no label: no name.
    assert records["Q90000003"]["name"] is None


def test_wikidata_fetch_sends_sparql_get_with_user_agent():
    session = FakeSession(lambda m, u, kw: response(200, load("wikidata_keylargo.json")))

    records = wikidata.fetch(KEY_LARGO, session)

    assert len(records) == 3
    method, url, kw = session.calls[0]
    assert (method, url) == ("GET", wikidata.SPARQL_URL)
    assert "wikibase:box" in kw["params"]["query"]
    assert kw["headers"]["User-Agent"] == USER_AGENT
    assert "sparql-results+json" in kw["headers"]["Accept"]


def test_wikidata_timeout_is_a_source_error():
    session = FakeSession(lambda m, u, kw: response(500, "java.util.concurrent.TimeoutException"))
    with pytest.raises(SourceError, match="500"):
        wikidata.fetch(KEY_LARGO, session)


# ---------------------------------------------------------------- TheDiveAPI (RapidAPI)
# thediveapi_cayman.json is trimmed from a live response (2026-12-01, Grand Cayman bbox).

GRAND_CAYMAN = (-81.45, 19.25, -81.05, 19.40)
TEST_KEY = "test-key-not-real"


def tda_site(i, lat=19.3, lon=-81.3):
    return {
        "id": f"site-{i}",
        "name": f"Site {i}",
        "latitude": lat,
        "longitude": lon,
        "region": "North America, Cayman Islands, Grand Cayman",
        "location": "Grand Cayman, Cayman Islands",
        "ocean": "Caribbean Sea",
        "description": "…",
        "description_updated_at": None,
    }


def test_thediveapi_parse_unescapes_names_and_keeps_the_place():
    from thermocline.pois import thediveapi

    records = thediveapi.parse(load("thediveapi_cayman.json"))

    by_name = {r["name"]: r for r in records}
    assert set(by_name) == {"Holiday Inn Drop-Off", "Ron's Wall", "Uss Kittiwake", "Eden Rock N&s"}
    holiday = by_name["Holiday Inn Drop-Off"]
    assert holiday["kind"] == "divespot" and holiday["source"] == "thediveapi"
    assert holiday["source_ref"] == "0b393c2f-7710-4980-b4a5-352ed8347538"  # the API's id
    assert round(holiday["lat"], 4) == 19.3355 and round(holiday["lon"], 4) == -81.3917
    assert holiday["description"] == "Grand Cayman, Cayman Islands"
    assert holiday["depth_m"] is None and holiday["url"] is None


def test_thediveapi_fetch_asks_the_bbox_endpoint_with_the_rapidapi_headers():
    from thermocline.pois import thediveapi

    session = FakeSession(lambda m, u, kw: response(200, load("thediveapi_cayman.json")))

    records = thediveapi.fetch(GRAND_CAYMAN, session, key=TEST_KEY)

    assert len(records) == 4
    assert len(session.calls) == 1  # under the 200 cap: one request
    method, url, kw = session.calls[0]
    assert (method, url) == (
        "GET",
        "https://world-scuba-diving-sites-api.p.rapidapi.com/divesites/gps",
    )
    assert kw["params"] == {
        "southWestLat": 19.25,
        "southWestLng": -81.45,
        "northEastLat": 19.40,
        "northEastLng": -81.05,
    }
    assert kw["headers"]["X-RapidAPI-Key"] == TEST_KEY
    assert kw["headers"]["X-RapidAPI-Host"] == "world-scuba-diving-sites-api.p.rapidapi.com"
    assert kw["headers"]["User-Agent"] == USER_AGENT


def test_thediveapi_full_answer_is_split_into_quarters_within_a_request_budget():
    from thermocline.pois import thediveapi

    def route(m, u, kw):
        p = kw["params"]
        if p["northEastLat"] - p["southWestLat"] > 0.1:  # the whole box: a full, capped page
            return response(200, {"success": True, "data": [tda_site(i) for i in range(200)]})
        # each quarter: two sites of its own, plus one already seen (merged by id)
        tag = f"{p['southWestLat']:.3f},{p['southWestLng']:.3f}"
        return response(
            200,
            {"success": True, "data": [tda_site(f"{tag}-a"), tda_site(f"{tag}-b"), tda_site(0)]},
        )

    session = FakeSession(route)
    records = thediveapi.fetch(GRAND_CAYMAN, session, key=TEST_KEY)

    assert len(session.calls) == 5  # the box, then its four quarters
    assert len(records) == 200 + 8  # duplicates by id kept once
    quarters = [c[2]["params"] for c in session.calls[1:]]
    assert {(q["southWestLat"], q["southWestLng"]) for q in quarters} == {
        (19.25, -81.45),
        (19.25, -81.25),
        (19.325, -81.45),
        (19.325, -81.25),
    }
    assert len(session.calls) <= thediveapi.MAX_REQUESTS


def test_thediveapi_needs_a_key_and_asks_nothing_without_one():
    from thermocline.pois import thediveapi

    session = FakeSession(lambda m, u, kw: response(200, {"success": True, "data": []}))
    with pytest.raises(SourceError, match="RAPIDAPI_KEY"):
        thediveapi.fetch(GRAND_CAYMAN, session, key=None)
    assert session.calls == []


@pytest.mark.parametrize(
    "status, body, match",
    [
        (403, {"message": "You are not subscribed to this API."}, "403"),
        (
            429,
            {
                "message": "You have exceeded the DAILY quota for Requests on your current plan, BASIC."
            },
            "429",
        ),
        (200, {"success": False, "error": "Invalid query parameter."}, "Invalid query"),
        (200, {"success": True, "data": "nope"}, "unexpected"),
    ],
)
def test_thediveapi_failures_are_source_errors_that_never_show_the_key(status, body, match):
    from thermocline.pois import thediveapi

    session = FakeSession(lambda m, u, kw: response(status, body))
    with pytest.raises(SourceError, match=match) as err:
        thediveapi.fetch(GRAND_CAYMAN, session, key=TEST_KEY)
    assert TEST_KEY not in str(err.value)


QUOTA = {"x-ratelimit-requests-remaining": "17", "x-ratelimit-requests-limit": "20"}


def with_headers(resp, headers):
    resp.headers.update(headers)
    return resp


def test_thediveapi_reports_requests_left_and_that_one_press_was_enough():
    from thermocline.pois import thediveapi

    session = FakeSession(
        lambda m, u, kw: with_headers(response(200, load("thediveapi_cayman.json")), QUOTA)
    )
    records = thediveapi.fetch(GRAND_CAYMAN, session, key=TEST_KEY)
    assert records.notes == {"remaining": 17, "limit": 20, "capped": False, "period": None}


def test_thediveapi_says_when_the_area_had_more_than_one_press_brings():
    from thermocline.pois import thediveapi

    full = {"success": True, "data": [tda_site(i) for i in range(200)]}
    session = FakeSession(lambda m, u, kw: with_headers(response(200, full), QUOTA))
    records = thediveapi.fetch(GRAND_CAYMAN, session, key=TEST_KEY)
    assert len(session.calls) == thediveapi.MAX_REQUESTS
    assert records.notes["capped"] is True


def test_thediveapi_used_up_and_refused_keys_say_so():
    from thermocline.pois import thediveapi

    quota = FakeSession(
        lambda m, u, kw: response(429, {"message": "You have exceeded the DAILY quota"})
    )
    with pytest.raises(SourceError, match="used up"):
        thediveapi.fetch(GRAND_CAYMAN, quota, key=TEST_KEY)
    refused = FakeSession(
        lambda m, u, kw: response(403, {"message": "You are not subscribed to this API."})
    )
    with pytest.raises(SourceError, match="refused"):
        thediveapi.fetch(GRAND_CAYMAN, refused, key=TEST_KEY)


# ---------------------------------------------------------------- World Dive Centres (RapidAPI)
# divecentres_cayman.json is trimmed from a live response (2026-12-01, Grand Cayman bbox).

MONTHLY = {
    "x-ratelimit-requests-remaining": "18",
    "x-ratelimit-requests-limit": "20",
    "x-ratelimit-requests-reset": "2678157",
}


def test_divecentres_parse_gives_dive_shops_and_merges_listings_of_one_place():
    from thermocline.pois import divecentres

    records = divecentres.parse(load("divecentres_cayman.json"))

    assert sorted(r["name"] for r in records) == [
        "CAYMAN AGGRESSOR V",
        "Don Foster's Dive Cayman, Ltd.",
        "Sunset House",
    ]  # Sunset House once
    foster = next(r for r in records if r["name"].startswith("Don Foster"))
    assert foster["kind"] == "dive_shop" and foster["source"] == "divecentres"
    assert (
        foster["description"]
        == "PADI 5 Star Dive Resort · Georgetown, Grand Cayman, Cayman Islands"
    )
    assert foster["source_ref"] == "1f1a687b-eb8b-4477-a030-d086dfec939a"
    assert foster["depth_m"] is None and foster["url"] is None


def test_divecentres_asks_once_per_fetch_with_the_rapidapi_headers():
    from thermocline.pois import divecentres

    session = FakeSession(
        lambda m, u, kw: with_headers(response(200, load("divecentres_cayman.json")), MONTHLY)
    )
    records = divecentres.fetch(GRAND_CAYMAN, session, key=TEST_KEY)

    assert len(session.calls) == 1
    method, url, kw = session.calls[0]
    assert (method, url) == ("GET", "https://world-dive-centres-api.p.rapidapi.com/divecentres/gps")
    assert kw["params"] == {
        "southWestLat": 19.25,
        "southWestLng": -81.45,
        "northEastLat": 19.40,
        "northEastLng": -81.05,
    }
    assert kw["headers"]["X-RapidAPI-Key"] == TEST_KEY
    assert kw["headers"]["X-RapidAPI-Host"] == "world-dive-centres-api.p.rapidapi.com"
    assert records.notes == {"remaining": 18, "limit": 20, "capped": False, "period": "month"}


def test_divecentres_full_answer_is_capped_not_split():
    from thermocline.pois import divecentres

    full = {
        "success": True,
        "data": [
            {
                "id": f"c{i}",
                "name": f"Shop {i}",
                "type": "PADI Dive Center",
                "location": "Somewhere",
                "latitude": 19.3 + i * 0.001,
                "longitude": -81.3,
                "number": i,
            }
            for i in range(200)
        ],
    }
    session = FakeSession(lambda m, u, kw: with_headers(response(200, full), MONTHLY))
    records = divecentres.fetch(GRAND_CAYMAN, session, key=TEST_KEY)
    assert len(session.calls) == 1  # the free plan is 20 requests a month: never more than one
    assert records.notes["capped"] is True


def test_divecentres_needs_the_key_and_says_when_the_month_is_used_up():
    from thermocline.pois import divecentres

    session = FakeSession(
        lambda m, u, kw: response(429, {"message": "You have exceeded the MONTHLY quota"})
    )
    with pytest.raises(SourceError, match="RAPIDAPI_KEY"):
        divecentres.fetch(GRAND_CAYMAN, session, key=None)
    assert session.calls == []
    with pytest.raises(SourceError, match="used up") as err:
        divecentres.fetch(GRAND_CAYMAN, session, key=TEST_KEY)
    assert TEST_KEY not in str(err.value)


def test_rapidapi_quota_period_comes_from_the_reset_header():
    from thermocline.pois import thediveapi

    daily = dict(QUOTA, **{"x-ratelimit-requests-reset": "85552"})
    session = FakeSession(
        lambda m, u, kw: with_headers(response(200, load("thediveapi_cayman.json")), daily)
    )
    assert thediveapi.fetch(GRAND_CAYMAN, session, key=TEST_KEY).notes["period"] == "day"
