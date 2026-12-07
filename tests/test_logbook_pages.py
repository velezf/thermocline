"""Server-rendered logbook pages: /dives/<id>, /logbook, /trips, /trips/<id>."""

import html
import json
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "thermocline" / "static"


def page(client, url, status=200):
    r = client.get(url)
    assert r.status_code == status, url
    return r.get_data(as_text=True)


def json_script(body, element_id):
    pattern = rf'<script type="application/json" id="{element_id}">(.*?)</script>'
    m = re.search(pattern, body, re.DOTALL)
    assert m, f"no #{element_id} JSON script"
    return json.loads(m.group(1))


def add_samples(conn, dive_id, rows):
    conn.executemany(
        "INSERT INTO sample (user_id, dive_id, t_s, depth_m, temp_c, ndl_s, deco_stop_m) VALUES (1, ?,?,?,?,?,?)",
        [(dive_id, *r) for r in rows],
    )
    conn.commit()


def add_conditions(conn, dive_id, **kw):
    cols = {"dive_id": dive_id, "user_id": 1, **kw}
    conn.execute(
        f"INSERT INTO conditions_snapshot ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        tuple(cols.values()),
    )
    conn.commit()


@pytest.fixture
def day(make_site, make_dive):
    """Two dives on one day at a site, and one dive with no site the next week."""
    site = make_site(name="Salt Pier", lat=12.0833, lon=-68.2833, kind="shore")
    first = make_dive(
        dive_number=41,
        start_local="2025-03-01T09:00:00",
        duration_s=3000,
        site_id=site,
    )
    second = make_dive(
        dive_number=42,
        start_local="2025-03-01T11:30:00",
        duration_s=2700,
        site_id=site,
        max_depth_m=21.4,
        avg_depth_m=11.2,
        min_temp_c=26.5,
        max_temp_c=27.5,
        gases_json='[{"o2": 0.32, "he": 0.0}]',
        tank="AL80",
        start_pressure_bar=200,
        end_pressure_bar=60,
        weight_kg=4.0,
        suit="3mm shorty",
        entry="shore",
        visibility_m=25.0,
        buddy="Sam Reyes",
        divemaster="Ana",
        rating=4,
        tags="macro, seahorse",
        journal="# Tarpon\n\n<script>alert(1)</script>",
    )
    later = make_dive(dive_number=43, start_local="2025-03-08T10:00:00", duration_s=1800)
    return {"site": site, "first": first, "second": second, "later": later}


# ---------------------------------------------------------------- /dives/<id>


def test_dive_sheet_404(client):
    page(client, "/dives/999", status=404)


def test_dive_sheet_renders_logbook_fields(client, day):
    body = page(client, f"/dives/{day['second']}")
    assert "No. 42" in body or ">42<" in body
    assert "Sat 1 Mar 2025" in body
    assert "11:30" in body
    assert "Salt Pier" in body
    assert "12.0833" in body and "-68.2833" in body
    for text in ("EAN32", "AL80", "3mm shorty", "shore", "Sam Reyes", "Ana", "macro", "seahorse"):
        assert text in body, text
    # SI values carried for units.js to format
    assert 'data-si="21.4"' in body
    assert 'data-si="11.2"' in body
    assert 'data-si="26.5"' in body and 'data-si-max="27.5"' in body  # temperature range
    assert 'data-si="200.0"' in body and 'data-si="60.0"' in body
    assert "45 min" in body  # bottom time
    assert 'data-rating="4"' in body
    assert 'class="stamp' in body  # signature / stamp box for printing


def test_dive_sheet_links_site_to_map(client, day):
    body = page(client, f"/dives/{day['second']}")
    assert f'href="/?site={day["site"]}' in body


def test_dive_sheet_editable_fields_name_their_contract_keys(client, day):
    body = page(client, f"/dives/{day['second']}")
    editable = set(re.findall(r'data-field="([a-z_]+)"', body))
    assert editable == {
        "title",
        "buddy",
        "divemaster",
        "rating",
        "visibility_m",
        "weight_kg",
        "suit",
        "tank",
        "start_pressure_bar",
        "end_pressure_bar",
        "entry",
        "tags",
    }


def test_surface_interval_from_previous_dive_same_day(client, day):
    body = page(client, f"/dives/{day['second']}")
    # 09:00 + 50 min -> 09:50; 11:30 - 09:50 = 1:40
    assert "1:40" in body
    # a week later: no interval shown
    later = page(client, f"/dives/{day['later']}")
    assert 'id="surface-interval"' not in later


def test_prev_next_navigation(client, day):
    body = page(client, f"/dives/{day['second']}")
    assert f'href="/dives/{day["first"]}" rel="prev"' in body
    assert f'href="/dives/{day["later"]}" rel="next"' in body
    first = page(client, f"/dives/{day['first']}")
    assert 'rel="prev"' not in first


def test_samples_are_embedded_as_json(client, conn, day):
    add_samples(
        conn,
        day["second"],
        [(10, 5.0, 27.0, None, None), (0, 0.0, 27.5, None, None), (20, 12.5, None, 0, 3.0)],
    )
    body = page(client, f"/dives/{day['second']}")
    samples = json_script(body, "dive-samples")
    assert [s["t_s"] for s in samples] == [0, 10, 20]
    assert samples[2] == {
        "t_s": 20,
        "depth_m": 12.5,
        "temp_c": None,
        "pressure_bar": None,
        "ppo2": None,
        "cns": None,
        "ndl_s": 0,
        "deco_stop_m": 3.0,
        "tts_s": None,
    }


def test_no_samples_embeds_empty_list(client, day):
    assert json_script(page(client, f"/dives/{day['first']}"), "dive-samples") == []


def test_the_profile_legend_names_temperature_by_depth(client, conn, day):
    """The panel beside the profile (ADR 0063), drawn by static/js/logbook/thermocline.js."""
    add_samples(conn, day["second"], [(0, 0.0, 27.5, None, None), (10, 5.0, 27.0, None, None)])
    body = page(client, f"/dives/{day['second']}")
    assert '<span class="key key-tz">temperature by depth</span>' in body
    assert "key-tz" not in page(client, f"/dives/{day['first']}")  # no samples, no legend


def test_the_chart_draws_its_depth_panel_from_the_thermocline_module(client):
    chart = (STATIC / "js" / "logbook" / "profilechart.js").read_text()
    assert 'from "./thermocline.js"' in chart
    assert client.get("/static/js/logbook/thermocline.js").status_code == 200
    css = (STATIC / "css" / "logbook.css").read_text()
    for name in (".pf-tz", ".pf-thermo-band", ".pf-note", ".key-tz"):
        assert name in css, name


def test_dive_data_json_for_the_page_script(client, day):
    data = json_script(page(client, f"/dives/{day['second']}"), "dive-data")
    assert data["id"] == day["second"]
    assert data["journal"].startswith("# Tarpon")
    assert data["site"]["name"] == "Salt Pier"


def test_journal_is_escaped(client, day):
    body = page(client, f"/dives/{day['second']}")
    assert "<script>alert(1)</script>" not in body
    assert html.escape("<script>alert(1)</script>", quote=False) in body or (
        "\\u003cscript\\u003e" in body
    )


def test_conditions_panel_from_snapshot(client, conn, day):
    add_conditions(
        conn,
        day["second"],
        sst_c=27.1,
        current_speed_ms=0.3,
        current_dir_deg=270,
        chlorophyll_mg_m3=0.12,
        kd490_per_m=0.04,
        wave_height_m=0.8,
        moon_phase=0.5,
        moon_illumination=1.0,
        dhw_c_weeks=2.5,
        bleaching_alert="Bleaching Watch",
        sources_json='{"sst_c": {"dataset": "NOAA OISST", "date_used": "2025-03-01"}}',
    )
    body = page(client, f"/dives/{day['second']}")
    assert 'id="conditions"' in body
    assert 'data-si="27.1"' in body
    assert "rotate(270" in body  # arrow points where the current flows
    assert "W" in body
    assert "0.12" in body and "0.04" in body and "very clear" in body
    assert 'data-si="0.8"' in body
    assert "Full moon" in body
    assert "Bleaching Watch" in body and "2.5" in body
    assert "NOAA OISST" in body
    assert 'data-action="capture-conditions"' not in body


def test_conditions_sources_are_a_short_list_under_a_summary(client, conn, day):
    """The sources of a real capture (URLs, grid cells, nested bleaching inputs) show as
    one tidy line per value inside a collapsed <details>, never as raw text."""
    sst_url = "https://coastwatch.pfeg.noaa.gov/erddap/griddap/jplMURSST41.json?sst%5B(MARK)%5D"
    sources = {
        "sst_c": {
            "dataset": "jplMURSST41",
            "date_used": "2025-03-01",
            "url": sst_url,
            "lat": 12.08,
            "lon": -68.28,
        },
        "chlorophyll_mg_m3": {
            "dataset": "chlaGapfilled",
            "date_used": "2025-02-27",
            "url": "https://example.org/chl",
            "lat": 12.1,
            "lon": -68.3,
        },
        "kd490_per_m": {
            "dataset": None,
            "date_used": None,
            "url": None,
            "reason": "no valid value (land, cloud or ice)",
            "tried": [{"dataset": "kd", "reason": "no valid value", "url": None}],
        },
        "bleaching_alert": {
            "dataset": "noaacrwbaa7dDaily",
            "date_used": "2025-03-01",
            "url": "https://example.org/baa",
            "method": "baa_to_alert (CRW)",
            "inputs": {"baa": 0.0, "dhw": 0.0},
            "input_sources": {"baa": {"dataset": "noaacrwbaa7dDaily"}},
        },
    }
    add_conditions(
        conn,
        day["second"],
        sst_c=27.1,
        captured_at="2025-03-02T08:00:00Z",
        sources_json=json.dumps(sources),
    )
    body = page(client, f"/dives/{day['second']}")
    m = re.search(r'<details class="sources">(.*?)</details>', body, re.DOTALL)
    assert m, "sources belong in a collapsed <details>"
    block = m.group(1)
    assert "Sun 2 Mar 2025" in block  # captured date in the summary line
    assert f'href="{html.escape(sst_url)}"' in block and ">jplMURSST41</a>" in block
    assert block.count("MARK") == 1  # the URL lives only in the href, never as text
    assert "Thu 27 Feb 2025" in block and "nearest day" in block
    assert "not available" in block
    assert "{'" not in body and "'dataset'" not in body  # no Python reprs anywhere
    assert "baa_to_alert" not in body and "-68.28" not in block


def test_conditions_absent_offers_capture(client, day):
    body = page(client, f"/dives/{day['second']}")
    assert 'data-action="capture-conditions"' in body
    assert f'data-url="/api/dives/{day["second"]}/conditions"' in body


def test_placed_dive_offers_change_site(client, day):
    """A placed dive's sheet opens the picker focused on that dive (docs/api.md, Pages)."""
    body = page(client, f"/dives/{day['second']}")
    assert f'href="/inbox?dive={day["second"]}"' in body
    assert "Change site" in body


def test_site_less_dive_links_to_inbox_and_has_no_map(client, day):
    body = page(client, f"/dives/{day['later']}")
    # every "Place this dive" opens the picker on this dive, not on the inbox's oldest dive
    targets = re.findall(r'href="([^"]*)"[^>]*>Place this dive<', body)
    assert targets and set(targets) == {f"/inbox?dive={day['later']}"}
    assert "maplibre-gl" not in body
    # no site, so no capture button either: conditions need a place
    assert 'data-action="capture-conditions"' not in body


def test_mini_map_uses_the_shared_maplibre_pin_and_basemap(client, day):
    """One MapLibre version and one basemap URL, owned by thermocline.web (ADR 0016)."""
    from markupsafe import escape

    from thermocline import web

    body = page(client, f"/dives/{day['second']}")
    assert 'type="importmap"' in body
    assert f"maplibre-gl@{web.MAPLIBRE_VERSION}/dist/maplibre-gl.mjs" in body
    assert web.MAPLIBRE_JS_SRI in body and web.MAPLIBRE_CSS_SRI in body
    assert f'data-tiles="{escape(web.ESRI_OCEAN_BASE_TILES)}"' in body
    assert f'data-maxzoom="{web.ESRI_OCEAN_MAXZOOM}"' in body
    assert f'data-attribution="{escape(web.ESRI_OCEAN_ATTRIBUTION)}"' in body
    # inland gaps in the ocean tiles show World Topo, as on the home map
    assert f'data-land-tiles="{escape(web.ESRI_WORLD_TOPO_TILES)}"' in body
    assert f'data-land-minzoom="{web.LAND_FALLBACK_MINZOOM}"' in body
    assert 'id="minimap"' in body and 'data-lat="12.0833"' in body
    assert set(re.findall(r"maplibre-gl@([\d.]+)", body)) == {web.MAPLIBRE_VERSION}


def test_logbook_keeps_no_maplibre_pin_of_its_own():
    from thermocline.logbook import pages

    assert not hasattr(pages, "MAPLIBRE_VERSION")
    assert not hasattr(pages, "OCEAN_TILES")


def test_sheet_loads_logbook_assets_and_print_styles(client, day):
    body = page(client, f"/dives/{day['second']}")
    assert "css/logbook.css" in body
    assert "js/logbook/dive.js" in body
    css = (STATIC / "css" / "logbook.css").read_text()
    assert "@media print" in css
    assert "var(--paper)" in css and "var(--ink)" in css


def test_trip_is_linked_from_the_sheet(client, day):
    tid = client.post("/api/trips", json={"name": "Bonaire", "dive_ids": [day["second"]]})
    tid = tid.get_json()["id"]
    body = page(client, f"/dives/{day['second']}")
    assert f'href="/trips/{tid}"' in body and "Bonaire" in body


# ---------------------------------------------------------------- /logbook


def test_logbook_empty(client):
    assert "No dives yet" in page(client, "/logbook")


def test_logbook_lists_newest_first_with_totals(client, day):
    body = page(client, "/logbook")
    rows = body[body.index("<tbody") :]
    positions = [rows.index(f'href="/dives/{day[k]}"') for k in ("later", "second", "first")]
    assert positions == sorted(positions)
    assert "Salt Pier" in body
    assert body.count('class="needs-site"') == 1  # only the site-less dive
    assert 'data-total="dives">3<' in body
    assert 'data-total="bottom">2:05<' in body  # 50 + 45 + 30 min
    assert 'data-total="deepest"' in body and 'data-si="21.4"' in body


def test_logbook_needs_site_opens_the_picker_on_that_dive(client, day):
    body = page(client, "/logbook")
    assert re.findall(r'class="needs-site" href="([^"]*)"', body) == [f"/inbox?dive={day['later']}"]


def test_logbook_rows_can_be_selected_for_batch_edit(client, day):
    body = page(client, "/logbook")
    assert 'id="batch-bar"' in body and 'id="batch-form"' in body
    picks = re.findall(r'<input type="checkbox" class="pick"[^>]*data-id="(\d+)"', body)
    assert sorted(map(int, picks)) == sorted(day[k] for k in ("first", "second", "later"))
    for field in ("buddy", "divemaster", "suit", "tank", "entry", "weight", "tags"):
        assert f'name="{field}"' in body, field


def test_logbook_rows_carry_filter_text(client, day):
    body = page(client, "/logbook")
    m = re.search(rf'<tr[^>]*data-id="{day["second"]}"[^>]*>', body)
    assert m
    row = m.group(0)
    assert "salt pier" in row.lower() and "sam reyes" in row.lower() and "seahorse" in row
    assert 'id="logbook-filter"' in body


# ---------------------------------------------------------------- trips


def test_trips_list_page(client, day):
    assert "No trips yet" in page(client, "/trips")
    client.post("/api/trips", json={"name": "Bonaire", "dive_ids": [day["first"], day["later"]]})
    body = page(client, "/trips")
    assert "Bonaire" in body
    assert "1 – 8 Mar 2025" in body
    assert "2 dives" in body


def test_trip_page(client, day):
    tid = client.post(
        "/api/trips",
        json={
            "name": "Bonaire",
            "journal": "Great **week**",
            "dive_ids": [day["later"], day["first"]],
        },
    ).get_json()["id"]
    body = page(client, f"/trips/{tid}")
    assert "Bonaire" in body
    assert "1 – 8 Mar 2025" in body
    # dives as cards, in dive order
    a = body.index(f'href="/dives/{day["first"]}"')
    b = body.index(f'href="/dives/{day["later"]}"')
    assert a < b
    assert json_script(body, "trip-data")["journal"] == "Great **week**"
    assert "js/logbook/trip.js" in body


def test_trip_page_404(client):
    page(client, "/trips/999", status=404)


def test_trip_without_dives_has_no_range(client):
    tid = client.post("/api/trips", json={"name": "Someday"}).get_json()["id"]
    body = page(client, f"/trips/{tid}")
    assert "Someday" in body and "No dives in this trip yet" in body


# ---------------------------------------------------------------- tags


def test_logbook_rows_show_tags_as_filter_chips(client, day):
    body = page(client, "/logbook")
    m = re.search(rf'<tr[^>]*data-id="{day["second"]}"[^>]*>.*?</tr>', body, re.DOTALL)
    assert m
    row = m.group(0)
    assert 'data-tags="macro, seahorse"' in row
    assert re.findall(r'<button type="button" class="tag[^"]*" data-tag="([^"]+)"', row) == [
        "macro",
        "seahorse",
    ]
    assert 'id="tag-filter"' in body


def test_logbook_and_sheet_embed_your_tags_by_use(client, day, make_dive):
    make_dive(tags="Macro, night")
    want = [
        {"tag": "macro", "count": 2},
        {"tag": "night", "count": 1},
        {"tag": "seahorse", "count": 1},
    ]
    assert json_script(page(client, "/logbook"), "tag-data") == want
    assert json_script(page(client, f"/dives/{day['first']}"), "tag-data") == want


def test_batch_form_offers_tag_suggestions(client, day):
    assert 'id="batch-tag-suggestions"' in page(client, "/logbook")


# ---------------------------------------------------------------- courses


def make_course(client, **body):
    r = client.post("/api/courses", json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]


def test_subnav_links_courses(client, day):
    for url in ("/logbook", "/trips", "/courses"):
        assert 'href="/courses"' in page(client, url), url


def test_courses_list_page(client, day):
    assert "No courses yet" in page(client, "/courses")
    make_course(
        client,
        name="Advanced Open Water Diver",
        agency="PADI",
        dive_ids=[day["first"], day["later"]],
    )
    body = page(client, "/courses")
    assert "Advanced Open Water Diver" in body and "PADI" in body
    assert "1 – 8 Mar 2025" in body and "2 dives" in body
    assert "js/logbook/course.js" in body


def test_course_page(client, day):
    cid = make_course(
        client,
        name="Advanced Open Water Diver",
        agency="PADI",
        instructor="Kim",
        journal="Deep and *navigation*",
        dive_ids=[day["later"], day["first"]],
    )
    body = page(client, f"/courses/{cid}")
    assert "Advanced Open Water Diver" in body and "Kim" in body and "PADI" in body
    assert "1 – 8 Mar 2025" in body
    a = body.index(f'href="/dives/{day["first"]}"')
    b = body.index(f'href="/dives/{day["later"]}"')
    assert a < b
    data = json_script(body, "course-data")
    assert data["journal"] == "Deep and *navigation*" and data["dive_ids"] == [
        day["first"],
        day["later"],
    ]
    assert "js/logbook/course.js" in body
    # every dive is offered in the membership picker
    picks = re.findall(r'<input type="checkbox" value="(\d+)"', body)
    assert sorted(map(int, picks)) == sorted(day[k] for k in ("first", "second", "later"))


def test_course_page_404(client):
    page(client, "/courses/999", status=404)


def test_course_cards_show_each_dive_s_tags(client, day):
    cid = make_course(client, name="Advanced Open Water Diver", dive_ids=[day["second"]])
    body = page(client, f"/courses/{cid}")
    assert '<span class="tag">macro</span>' in body and '<span class="tag">seahorse</span>' in body


def test_logbook_groups_a_course_s_dives_under_one_header(client, day):
    cid = make_course(
        client,
        name="Advanced Open Water Diver",
        agency="PADI",
        dive_ids=[day["first"], day["second"]],
    )
    body = page(client, "/logbook")
    headers = re.findall(r'<tr class="course-row"[^>]*>.*?</tr>', body, re.DOTALL)
    assert len(headers) == 1
    assert f'href="/courses/{cid}"' in headers[0] and "Advanced Open Water Diver" in headers[0]
    assert "PADI" in headers[0] and "2 dives" in headers[0]
    # newest first: the ungrouped later dive, then the header, then the course's two dives
    pos = body.index
    assert (
        pos(f'data-id="{day["later"]}"')
        < pos('class="course-row"')
        < pos(f'data-id="{day["second"]}"')
        < pos(f'data-id="{day["first"]}"')
    )
    grouped = re.findall(r'<tr class="in-course"[^>]*data-id="(\d+)"', body)
    assert sorted(map(int, grouped)) == sorted([day["first"], day["second"]])
    row = re.search(rf'<tr[^>]*data-id="{day["first"]}"[^>]*>', body).group(0)
    assert "advanced open water diver" in row.lower()  # the filter finds a course's dives


def test_logbook_course_interrupted_by_another_dive_gets_two_headers(client, day):
    make_course(client, name="Open Water Diver", dive_ids=[day["first"], day["later"]])
    body = page(client, "/logbook")
    assert body.count('<tr class="course-row"') == 2
    assert body.count("1 of 2 dives") == 2


def test_logbook_offers_add_to_course(client, day):
    cid = make_course(client, name="Open Water Diver", agency="PADI", dive_ids=[day["first"]])
    body = page(client, "/logbook")
    assert 'id="batch-course-open"' in body and 'id="course-form"' in body
    assert json_script(body, "course-data") == [
        {"id": cid, "name": "Open Water Diver", "agency": "PADI", "dive_ids": [day["first"]]}
    ]


def test_course_is_linked_from_the_sheet(client, day):
    cid = make_course(
        client, name="Advanced Open Water Diver", agency="PADI", dive_ids=[day["second"]]
    )
    body = page(client, f"/dives/{day['second']}")
    assert f'href="/courses/{cid}"' in body and "Advanced Open Water Diver" in body
    assert f'href="/courses/{cid}"' not in page(client, f"/dives/{day['first']}")


# ---------------------------------------------------------------- trips on the logbook list


def make_trip(client, **body):
    r = client.post("/api/trips", json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]


def row_tag(body, dive_id):
    return re.search(rf'<tr[^>]*data-id="{dive_id}"[^>]*>', body).group(0)


def trip_headers(body):
    return re.findall(r'<tr class="trip-row"[^>]*>.*?</tr>', body, re.DOTALL)


def test_logbook_groups_a_trip_s_dives_under_one_header(client, day):
    tid = make_trip(client, name="Bonaire 2025", dive_ids=[day["first"], day["second"]])
    body = page(client, "/logbook")
    headers = trip_headers(body)
    assert len(headers) == 1
    assert f'href="/trips/{tid}"' in headers[0] and "Bonaire 2025" in headers[0]
    assert "1 Mar 2025" in headers[0] and "2 dives" in headers[0]
    # newest first: the later dive (no trip), then the header, then the trip's two dives
    pos = body.index
    assert (
        pos(f'data-id="{day["later"]}"')
        < pos('class="trip-row"')
        < pos(f'data-id="{day["second"]}"')
        < pos(f'data-id="{day["first"]}"')
    )
    assert "data-trip-run" in row_tag(body, day["first"])
    assert "data-trip-run" in row_tag(body, day["second"])
    assert "data-trip-run" not in row_tag(body, day["later"])
    assert "bonaire 2025" in row_tag(body, day["first"]).lower()  # the filter finds a trip's dives


def test_logbook_trip_interrupted_by_another_dive_gets_two_headers(client, day):
    make_trip(client, name="Curaçao", dive_ids=[day["first"], day["later"]])
    headers = trip_headers(page(client, "/logbook"))
    assert len(headers) == 2
    for h in headers:
        assert "1 of 2 dives" in h and "1 – 8 Mar 2025" in h  # the whole trip's dates


def test_logbook_nests_a_course_inside_its_trip(client, day):
    make_trip(client, name="Bonaire 2025", dive_ids=[day["first"], day["second"], day["later"]])
    make_course(client, name="Advanced Open Water Diver", dive_ids=[day["first"], day["second"]])
    body = page(client, "/logbook")
    headers = trip_headers(body)
    assert len(headers) == 1 and "3 dives" in headers[0]
    assert body.count('<tr class="course-row"') == 1
    pos = body.index
    assert (
        pos('class="trip-row"')
        < pos(f'data-id="{day["later"]}"')
        < pos('class="course-row"')
        < pos(f'data-id="{day["second"]}"')
        < pos(f'data-id="{day["first"]}"')
    )
    course_header = re.search(r'<tr class="course-row"[^>]*>', body).group(0)
    assert "data-trip-run" in course_header
    first = row_tag(body, day["first"])
    assert 'class="in-course"' in first and "data-trip-run" in first


def test_logbook_course_split_by_a_trip_gets_a_header_on_each_side(client, day):
    make_trip(client, name="Bonaire 2025", dive_ids=[day["later"]])
    make_course(client, name="Open Water Diver", dive_ids=[day["second"], day["later"]])
    body = page(client, "/logbook")
    assert len(trip_headers(body)) == 1
    assert body.count('<tr class="course-row"') == 2
    assert body.count("1 of 2 dives") == 2


def test_logbook_offers_add_to_trip(client, day):
    tid = make_trip(client, name="Curaçao", dive_ids=[day["first"]])
    empty = make_trip(client, name="Bonaire 2026")  # no dives yet, so newest
    body = page(client, "/logbook")
    assert 'id="batch-trip-open"' in body and 'id="trip-form"' in body
    assert json_script(body, "trip-data") == [
        {"id": empty, "name": "Bonaire 2026", "dive_ids": []},
        {"id": tid, "name": "Curaçao", "dive_ids": [day["first"]]},
    ]


# ---------------------------------------------------------------- dive titles


def test_dive_sheet_title_is_editable_and_names_the_page(client, conn, day):
    conn.execute("UPDATE dive SET title = ? WHERE id = ?", ("Seahorse hunt", day["second"]))
    conn.commit()
    body = page(client, f"/dives/{day['second']}")
    assert re.search(r'data-field="title"[^>]*>Seahorse hunt</span>', body)
    assert "<title>Dive 42 · Seahorse hunt · Salt Pier" in body


def test_untitled_dive_offers_a_title(client, day):
    body = page(client, f"/dives/{day['first']}")
    assert re.search(r'data-field="title"[^>]*data-placeholder="Add a title"', body)
    assert "<title>Dive 41 · Salt Pier" in body


def test_logbook_filter_finds_a_dive_by_title(client, conn, day):
    conn.execute("UPDATE dive SET title = ? WHERE id = ?", ("Seahorse hunt", day["second"]))
    conn.commit()
    row = re.search(rf'<tr[^>]*data-id="{day["second"]}"[^>]*>', page(client, "/logbook")).group(0)
    assert "Seahorse hunt" in row


def test_dive_cards_show_the_title(client, conn, day):
    conn.execute("UPDATE dive SET title = ? WHERE id = ?", ("Navigation", day["first"]))
    conn.commit()
    tid = client.post(
        "/api/trips", json={"name": "Bonaire", "dive_ids": [day["first"]]}
    ).get_json()["id"]
    assert '<span class="card-title">Navigation</span>' in page(client, f"/trips/{tid}")


# ---------------------------------------------------------------- sites by area


@pytest.fixture
def areas(make_site, make_dive):
    kl = make_site(
        name="Molasses Reef", lat=25.01, lon=-80.38, area="Key Largo", country="United States"
    )
    make_site(name="French Reef", lat=25.03, lon=-80.35, area="Key Largo", country="United States")
    bon = make_site(name="Salt Pier", lat=12.08, lon=-68.28, area="Bonaire", country="Netherlands")
    loose = make_site(name="Lake Allure", lat=39.9, lon=-76.17, country="United States")
    for _ in range(2):
        make_dive(site_id=kl)
    make_dive(site_id=bon)
    return {"kl": kl, "bon": bon, "loose": loose}


def test_sites_page_groups_by_country_then_area(client, areas):
    body = page(client, "/sites")
    assert body.index("Netherlands") < body.index("United States")
    rows = re.findall(r'<tr class="area-row"[^>]*>.*?</tr>', body, re.DOTALL)
    assert len(rows) == 3  # Bonaire; Key Largo; no area (United States)
    assert "Key Largo" in rows[1] and "2 sites" in rows[1] and "2 dives" in rows[1]
    assert "No area yet" in rows[2]
    assert f'href="/?site={areas["kl"]}&amp;lat=25.01&amp;lon=-80.38"' in body
    picks = re.findall(r'<input type="checkbox" class="pick" data-id="(\d+)"', body)
    assert len(picks) == 4
    assert 'id="fill-areas"' in body  # Lake Allure has no area
    from thermocline.api.areas import AREA_NEAR_M

    assert f"within {round(AREA_NEAR_M / 1000)} km" in body
    assert "js/logbook/sites.js" in body
    assert json_script(body, "area-data") == [
        {"area": "Bonaire", "country": "Netherlands"},
        {"area": "Key Largo", "country": "United States"},
    ]


def test_sites_page_empty(client):
    assert "No sites yet" in page(client, "/sites")


def test_sites_page_offers_no_fill_when_every_site_has_a_place(client, make_site):
    make_site(name="Salt Pier", area="Bonaire", country="Netherlands")
    assert 'id="fill-areas"' not in page(client, "/sites")


def test_sites_page_offers_edit_for_a_selected_site(client, areas, conn):
    conn.execute("UPDATE site SET kind = 'reef' WHERE id = ?", (areas["kl"],))
    conn.execute(  # wishlist and notes are the account's own (ADR 0055)
        "INSERT INTO site_note (user_id, site_id, wishlist, notes) VALUES (1, ?, 1, ?)",
        (areas["kl"], "Mooring 21"),
    )
    conn.commit()
    body = page(client, "/sites")
    bar = re.search(r'<form class="batch-bar[^"]*" id="area-bar".*?</form>', body, re.DOTALL).group(
        0
    )
    assert 'id="site-edit-open"' in bar and ">Edit</button>" in bar
    assert 'id="site-form"' in body
    sites = {s["id"]: s for s in json_script(body, "site-data")}
    assert len(sites) == 4
    assert sites[areas["kl"]] == {
        "id": areas["kl"],
        "name": "Molasses Reef",
        "kind": "reef",
        "area": "Key Largo",
        "country": "United States",
        "wishlist": True,
        "notes": "Mooring 21",
        "lat": 25.01,
        "lon": -80.38,
        "editable": True,  # the account added it (ADR 0055)
        "visibility": "shared",
    }
    loose = sites[areas["loose"]]
    assert loose["area"] == "" and loose["kind"] == "other" and loose["wishlist"] is False


def test_subnav_links_sites(client, day):
    for url in ("/logbook", "/trips", "/courses", "/sites"):
        assert 'href="/sites"' in page(client, url), url


def test_subnav_links_data(client, day):
    for url in ("/logbook", "/trips", "/courses", "/sites"):
        assert 'href="/data"' in page(client, url), url


def test_dive_sheet_shows_the_site_s_area_and_country(client, areas, conn):
    dive = conn.execute("SELECT id FROM dive WHERE site_id = ?", (areas["kl"],)).fetchone()[0]
    body = page(client, f"/dives/{dive}")
    assert '<span class="site-area">Key Largo · United States</span>' in body


def test_logbook_filter_matches_area_and_country(client, areas, conn):
    dive = conn.execute("SELECT id FROM dive WHERE site_id = ?", (areas["bon"],)).fetchone()[0]
    row = re.search(rf'<tr[^>]*data-id="{dive}"[^>]*>', page(client, "/logbook")).group(0)
    assert "Bonaire" in row and "Netherlands" in row
