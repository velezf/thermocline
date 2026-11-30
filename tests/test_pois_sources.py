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
    [("30", 30.0), ("30 m", 30.0), ("18.5m", 18.5), ("100 ft", 30.48), ("60'", 18.288),
     ("deep", None), ("", None), ("12;40", 12.0)],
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
    assert "wreck showing any portion of hull or superstructure" in vigilant[
        "description"
    ].lower()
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
        (urlsplit(u).path.split("/")[-4], urlsplit(u).path.split("/")[-2],
         kw["params"]["resultOffset"])
        for _, u, kw in session.calls
    )
    assert offsets == [
        ("enc_approach", "36", 0), ("enc_approach", "36", 3), ("enc_approach", "36", 6),
        ("enc_approach", "39", 0), ("enc_approach", "39", 3), ("enc_approach", "39", 6),
        ("enc_coastal", "30", 0), ("enc_coastal", "33", 0),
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
    session = FakeSession(
        noaa_router({("enc_approach", "39", "0"): "noaa_error_400.json"})
    )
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

