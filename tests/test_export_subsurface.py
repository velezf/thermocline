"""Export to Subsurface XML (thermocline.export, docs/api.md "Export", ADR 0023).

Shapes mirror what Subsurface itself writes (durations "45:00 min", depths "21.4 m",
temperatures "26.5 C", pressures "200.0 bar", site uuids as hex, gps "lat lon").
"""

import xml.etree.ElementTree as ET

import pytest

from thermocline.export import subsurface as ss


def export(client):
    r = client.get("/export/subsurface.ssrf")
    assert r.status_code == 200
    return r, ET.fromstring(r.data)


def add_samples(conn, dive_id, rows):
    cols = "dive_id, t_s, depth_m, temp_c, pressure_bar, ppo2, cns, ndl_s, deco_stop_m, tts_s"
    conn.executemany(
        f"INSERT INTO sample (user_id, {cols}) VALUES (1, ?,?,?,?,?,?,?,?,?,?)",
        [(dive_id, *r) for r in rows],
    )
    conn.commit()


@pytest.mark.parametrize(
    "value, unit, text",
    [
        (21.4, "m", "21.4 m"),
        (12, "m", "12.0 m"),
        (26.4567, "C", "26.457 C"),
        (1.01325, "bar", "1.013 bar"),
        (0.0, "m", "0.0 m"),
    ],
)
def test_milli_values_like_subsurface(value, unit, text):
    assert ss.milli(value, unit) == text


@pytest.mark.parametrize(
    "seconds, text", [(0, "0:00 min"), (59, "0:59 min"), (2700, "45:00 min"), (4530, "75:30 min")]
)
def test_durations_like_subsurface(seconds, text):
    assert ss.duration(seconds) == text


def test_route_downloads_an_ssrf_file(client):
    r, root = export(client)
    assert r.headers["Content-Disposition"].startswith("attachment; filename=thermocline-")
    assert r.headers["Content-Disposition"].endswith(".ssrf")
    assert root.tag == "divelog" and root.get("version") == "3"
    assert root.find("divesites") is not None and root.find("dives") is not None


def test_sites_carry_gps_kind_wishlist_and_notes(client, make_site, make_dive):
    sid = make_site(
        name="Spiegel Grove",
        lat=25.0667,
        lon=-80.315,
        kind="wreck",
        wishlist=1,
        notes="Penetration & swim-throughs",
    )
    make_dive(site_id=sid)  # the export carries the sites of your dives (ADR 0055)
    _, root = export(client)
    site = root.find("divesites/site")
    assert site.get("name") == "Spiegel Grove"
    assert site.get("gps") == "25.066700 -80.315000"
    assert site.get("description") == "wreck · wishlist"
    assert site.findtext("notes") == "Penetration & swim-throughs"
    assert site.get("uuid").strip() == f"{ss.site_uuid(sid):x}"


def test_dive_fields(client, conn, make_site, make_dive):
    sid = make_site(name="Molasses Reef")
    did = make_dive(
        dive_number=42,
        start_local="2025-03-01T11:30:00",
        duration_s=2700,
        site_id=sid,
        max_depth_m=21.4,
        avg_depth_m=11.2,
        min_temp_c=26.5,
        max_temp_c=27.5,
        surface_pressure_bar=1.013,
        computer_vendor="Shearwater",
        computer_model="Peregrine",
        computer_serial="95606608",
        gases_json='[{"o2": 0.32, "he": 0.0}]',
        tank="AL80",
        start_pressure_bar=200,
        end_pressure_bar=60,
        weight_kg=4.0,
        suit="3mm shorty",
        entry="boat",
        visibility_m=25.0,
        buddy="Sam",
        divemaster="Ana",
        rating=4,
        tags="macro, seahorse",
        journal="# Tarpon\nlots",
    )
    _, root = export(client)
    dive = root.find("dives/dive")
    assert {k: dive.get(k) for k in ("number", "date", "time", "duration", "rating", "tags")} == {
        "number": "42",
        "date": "2025-03-01",
        "time": "11:30:00",
        "duration": "45:00 min",
        "rating": "4",
        "tags": "macro, seahorse",
    }
    assert dive.get("divesiteid").strip() == f"{ss.site_uuid(sid):x}"
    assert (dive.findtext("buddy"), dive.findtext("divemaster"), dive.findtext("suit")) == (
        "Sam",
        "Ana",
        "3mm shorty",
    )
    assert dive.findtext("notes") == "# Tarpon\nlots"
    cyl = dive.find("cylinder")
    assert {k: cyl.get(k) for k in ("description", "o2", "start", "end")} == {
        "description": "AL80",
        "o2": "32.0%",
        "start": "200.0 bar",
        "end": "60.0 bar",
    }
    assert dive.find("weightsystem").get("weight") == "4.0 kg"
    dc = dive.find("divecomputer")
    assert dc.get("model") == "Shearwater Peregrine"
    assert (dc.find("depth").get("max"), dc.find("depth").get("mean")) == ("21.4 m", "11.2 m")
    assert dc.find("temperature").get("water") == "26.5 C"
    assert dc.find("surface").get("pressure") == "1.013 bar"
    extra = {e.get("key"): e.get("value") for e in dc.findall("extradata")}
    assert extra == {"Serial": "95606608", "Visibility": "25.0 m", "Entry": "boat"}
    assert did


def test_samples(client, conn, make_dive):
    did = make_dive(computer_model="Peregrine")
    add_samples(
        conn,
        did,
        [
            (0, 0.0, 27.0, None, None, None, None, None, None),
            (10, 5.0, 26.8, 200.0, 0.42, 0.05, 2700, None, 0),
            (20, 30.5, None, 190.5, None, 0.12, None, 3.0, 300),
        ],
    )
    _, root = export(client)
    s = [dict(e.attrib) for e in root.findall("dives/dive/divecomputer/sample")]
    assert s[0] == {"time": "0:00 min", "depth": "0.0 m", "temp": "27.0 C"}
    assert s[1] == {
        "time": "0:10 min",
        "depth": "5.0 m",
        "temp": "26.8 C",
        "pressure": "200.0 bar",
        "po2": "0.42 bar",
        "cns": "5%",
        "ndl": "45:00 min",
        "tts": "0:00 min",
    }
    assert s[2] == {
        "time": "0:20 min",
        "depth": "30.5 m",
        "pressure": "190.5 bar",
        "cns": "12%",
        "stopdepth": "3.0 m",
        "in_deco": "1",
        "tts": "5:00 min",
    }


def test_air_has_no_o2_and_trimix_has_helium(client, make_dive):
    make_dive(gases_json='[{"o2": 0.21, "he": 0.0}, {"o2": 0.18, "he": 0.45}]')
    _, root = export(client)
    cyls = root.findall("dives/dive/cylinder")
    assert cyls[0].get("o2") is None and cyls[0].get("he") is None
    assert (cyls[1].get("o2"), cyls[1].get("he")) == ("18.0%", "45.0%")


def test_trips_wrap_their_dives(client, conn, make_dive):
    cur = conn.execute(
        "INSERT INTO trip (user_id, name, journal) VALUES (1, 'Bonaire 2025', 'Shore <3 & sun')"
    )
    conn.commit()
    trip = cur.lastrowid
    make_dive(start_local="2025-03-02T09:00:00", trip_id=trip)
    make_dive(start_local="2025-03-01T09:00:00", trip_id=trip)
    make_dive(start_local="2025-04-01T09:00:00")
    _, root = export(client)
    t = root.find("dives/trip")
    assert (t.get("location"), t.get("date"), t.get("time")) == (
        "Bonaire 2025",
        "2025-03-01",
        "09:00:00",
    )
    assert t.findtext("notes") == "Shore <3 & sun"
    assert [d.get("date") for d in t.findall("dive")] == ["2025-03-01", "2025-03-02"]
    assert [d.get("date") for d in root.findall("dives/dive")] == ["2025-04-01"]


def test_cli_writes_the_file(runner, make_dive, tmp_path):
    make_dive()
    make_dive()
    out = tmp_path / "log.ssrf"
    r = runner.invoke(args=["export-subsurface", str(out)])
    assert r.exit_code == 0, r.output
    assert "exported 2 dives" in r.output
    assert len(ET.parse(out).getroot().findall("dives/dive")) == 2


def test_logbook_leaves_the_export_to_the_data_tab(client, make_dive):
    make_dive()
    body = client.get("/logbook").get_data(as_text=True)
    assert 'href="/export/subsurface.ssrf"' not in body
    assert 'href="/data"' in body
    assert 'href="/export/subsurface.ssrf"' in client.get("/data").get_data(as_text=True)
