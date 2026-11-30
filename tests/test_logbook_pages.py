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
        "INSERT INTO sample (dive_id, t_s, depth_m, temp_c, ndl_s, deco_stop_m) VALUES (?,?,?,?,?,?)",
        [(dive_id, *r) for r in rows],
    )
    conn.commit()


def add_conditions(conn, dive_id, **kw):
    cols = {"dive_id": dive_id, **kw}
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
        dive_number=41, start_local="2025-03-01T09:00:00", duration_s=3000, site_id=site,
    )
    second = make_dive(
        dive_number=42, start_local="2025-03-01T11:30:00", duration_s=2700, site_id=site,
        max_depth_m=21.4, avg_depth_m=11.2, min_temp_c=26.5, max_temp_c=27.5,
        gases_json='[{"o2": 0.32, "he": 0.0}]', tank="AL80", start_pressure_bar=200,
        end_pressure_bar=60, weight_kg=4.0, suit="3mm shorty", entry="shore",
        visibility_m=25.0, buddy="Sam Reyes", divemaster="Ana", rating=4,
        tags="macro, seahorse", journal="# Tarpon\n\n<script>alert(1)</script>",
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
        "buddy", "divemaster", "rating", "visibility_m", "weight_kg", "suit", "tank",
        "start_pressure_bar", "end_pressure_bar", "entry", "tags",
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
    add_samples(conn, day["second"], [(10, 5.0, 27.0, None, None), (0, 0.0, 27.5, None, None),
                                      (20, 12.5, None, 0, 3.0)])
    body = page(client, f"/dives/{day['second']}")
    samples = json_script(body, "dive-samples")
    assert [s["t_s"] for s in samples] == [0, 10, 20]
    assert samples[2] == {
        "t_s": 20, "depth_m": 12.5, "temp_c": None, "pressure_bar": None, "ppo2": None,
        "cns": None, "ndl_s": 0, "deco_stop_m": 3.0, "tts_s": None,
    }


def test_no_samples_embeds_empty_list(client, day):
    assert json_script(page(client, f"/dives/{day['first']}"), "dive-samples") == []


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
        conn, day["second"], sst_c=27.1, current_speed_ms=0.3, current_dir_deg=270,
        chlorophyll_mg_m3=0.12, kd490_per_m=0.04, wave_height_m=0.8, moon_phase=0.5,
        moon_illumination=1.0, dhw_c_weeks=2.5, bleaching_alert="Bleaching Watch",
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
        "sst_c": {"dataset": "jplMURSST41", "date_used": "2025-03-01", "url": sst_url,
                  "lat": 12.08, "lon": -68.28},
        "chlorophyll_mg_m3": {"dataset": "chlaGapfilled", "date_used": "2025-02-27",
                              "url": "https://example.org/chl", "lat": 12.1, "lon": -68.3},
        "kd490_per_m": {"dataset": None, "date_used": None, "url": None,
                        "reason": "no valid value (land, cloud or ice)",
                        "tried": [{"dataset": "kd", "reason": "no valid value", "url": None}]},
        "bleaching_alert": {"dataset": "noaacrwbaa7dDaily", "date_used": "2025-03-01",
                            "url": "https://example.org/baa", "method": "baa_to_alert (CRW)",
                            "inputs": {"baa": 0.0, "dhw": 0.0},
                            "input_sources": {"baa": {"dataset": "noaacrwbaa7dDaily"}}},
    }
    add_conditions(conn, day["second"], sst_c=27.1, captured_at="2025-03-02T08:00:00Z",
                   sources_json=json.dumps(sources))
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
    rows = body[body.index("<tbody"):]
    positions = [rows.index(f'href="/dives/{day[k]}"') for k in ("later", "second", "first")]
    assert positions == sorted(positions)
    assert "Salt Pier" in body
    assert body.count('class="needs-site"') == 1  # only the site-less dive
    assert 'data-total="dives">3<' in body
    assert 'data-total="bottom">2:05<' in body  # 50 + 45 + 30 min
    assert 'data-total="deepest"' in body and 'data-si="21.4"' in body


def test_logbook_needs_site_opens_the_picker_on_that_dive(client, day):
    body = page(client, "/logbook")
    assert re.findall(r'class="needs-site" href="([^"]*)"', body) == [
        f"/inbox?dive={day['later']}"
    ]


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
        json={"name": "Bonaire", "journal": "Great **week**", "dive_ids": [day["later"], day["first"]]},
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
