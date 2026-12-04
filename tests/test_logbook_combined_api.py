"""Combined dives API (/api/combinations): docs/api.md "Logbook, journal, trips, courses,
sites", ADR 0051. A combination groups the logs of one dive; it never merges them."""

import xml.etree.ElementTree as ET

import pytest


@pytest.fixture
def reef(make_site):
    return make_site(name="Salt Pier", lat=12.0833, lon=-68.2833)


@pytest.fixture
def split(make_dive, reef):
    """One dive split by a brief surfacing: 09:00 for 30 min, then 09:33 for 20 min."""
    first = make_dive(
        dive_number=41,
        start_local="2025-03-01T09:00:00",
        duration_s=1800,
        site_id=reef,
        max_depth_m=14.2,
        min_temp_c=27.0,
        max_temp_c=28.0,
    )
    second = make_dive(
        dive_number=42,
        start_local="2025-03-01T09:33:00",
        duration_s=1200,
        site_id=reef,
        max_depth_m=8.5,
        min_temp_c=26.5,
        max_temp_c=27.5,
    )
    return first, second


def create(client, ids):
    r = client.post("/api/combinations", json={"dive_ids": ids})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def refused(client, ids, status=409):
    r = client.post("/api/combinations", json={"dive_ids": ids})
    assert r.status_code == status, r.get_json()
    body = r.get_json()
    assert isinstance(body.get("error"), str) and body["error"]
    return body


def stored(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


# ---------------------------------------------------------------- create and read


def test_create_from_a_split_dive(client, conn, split):
    first, second = split
    combo = create(client, [second, first])
    assert combo["dive_ids"] == [first, second]  # dive order, not request order
    assert combo["start_local"] == "2025-03-01T09:00:00"
    assert combo["duration_s"] == 50 * 60  # 30 + 20 min: the 3 min at the surface is not counted
    assert combo["max_depth_m"] == 14.2  # the deepest part
    assert combo["min_temp_c"] == 26.5  # the coldest part
    assert "created_at" in combo and isinstance(combo["id"], int)
    rows = conn.execute("SELECT dive_id, combination_id FROM combination_dive").fetchall()
    assert {r[0]: r[1] for r in rows} == {first: combo["id"], second: combo["id"]}


def test_two_computers_on_one_dive_overlap(client, make_dive, reef):
    """Overlapping logs: the time is the union of the intervals, not the sum."""
    a = make_dive(
        start_local="2025-03-01T10:00:00", duration_s=3000, site_id=reef, computer_serial="AAA111"
    )
    b = make_dive(
        start_local="2025-03-01T10:02:00", duration_s=3000, site_id=reef, computer_serial="BBB222"
    )
    combo = create(client, [a, b])
    assert combo["duration_s"] == 52 * 60


def test_three_logs_chained_by_short_gaps(client, make_dive, reef):
    ids = [
        make_dive(start_local="2025-03-01T09:00:00", duration_s=600, site_id=reef),
        make_dive(start_local="2025-03-01T09:15:00", duration_s=600, site_id=reef),
        make_dive(start_local="2025-03-01T09:30:00", duration_s=600, site_id=reef),
    ]
    assert create(client, ids)["duration_s"] == 30 * 60


def test_a_log_inside_another_does_not_add_time(client, make_dive, reef):
    a = make_dive(start_local="2025-03-01T10:00:00", duration_s=3600, site_id=reef)
    b = make_dive(start_local="2025-03-01T10:10:00", duration_s=600, site_id=reef)
    c = make_dive(start_local="2025-03-01T11:05:00", duration_s=600, site_id=reef)
    # c starts 5 min after a ends (not after b ends, 45 min earlier)
    assert create(client, [a, b, c])["duration_s"] == 70 * 60


def test_a_dive_may_cross_midnight(client, make_dive, reef):
    a = make_dive(start_local="2025-03-01T23:50:00", duration_s=900, site_id=reef)
    b = make_dive(start_local="2025-03-02T00:08:00", duration_s=600, site_id=reef)
    assert create(client, [a, b])["start_local"] == "2025-03-01T23:50:00"


def test_two_unplaced_logs_may_be_combined(client, make_dive):
    a = make_dive(start_local="2025-03-01T10:00:00", duration_s=600)
    b = make_dive(start_local="2025-03-01T10:12:00", duration_s=600)
    assert create(client, [a, b])["dive_ids"] == [a, b]


def test_missing_values_are_ignored(client, make_dive, reef):
    a = make_dive(
        start_local="2025-03-01T10:00:00", duration_s=None, max_depth_m=None, site_id=reef
    )
    b = make_dive(
        start_local="2025-03-01T10:05:00",
        duration_s=600,
        max_depth_m=9.0,
        min_temp_c=None,
        site_id=reef,
    )
    combo = create(client, [a, b])
    assert combo["duration_s"] == 600 and combo["max_depth_m"] == 9.0
    assert combo["min_temp_c"] is None


def test_read_a_combination(client, split):
    combo = create(client, list(split))
    r = client.get(f"/api/combinations/{combo['id']}")
    assert r.status_code == 200
    assert r.get_json() == combo


def test_read_unknown_is_404(client):
    r = client.get("/api/combinations/999")
    assert r.status_code == 404 and "error" in r.get_json()


# ---------------------------------------------------------------- provenance


def test_combining_and_splitting_never_touch_the_parts(client, conn, split):
    first, second = split
    conn.executemany(
        "INSERT INTO sample (user_id, dive_id, t_s, depth_m) VALUES (1, ?, ?, ?)",
        [(first, 0, 0.0), (first, 10, 5.0), (second, 0, 0.0), (second, 10, 3.0)],
    )
    conn.executemany(
        "INSERT INTO raw_log (user_id, dive_id, format, data) VALUES (1, ?, 'shearwater-sw-pnf', ?)",
        [(first, b"\x01\x02"), (second, b"\x03\x04")],
    )
    conn.execute(
        "INSERT INTO conditions_snapshot (user_id, dive_id, sst_c) VALUES (1, ?, 27.1)", (first,)
    )
    conn.execute(
        "INSERT INTO conditions_snapshot (user_id, dive_id, sst_c) VALUES (1, ?, 27.3)", (second,)
    )
    conn.commit()

    def snapshot():
        return [
            [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2")]
            for t in ("dive", "sample", "raw_log", "conditions_snapshot")
        ]

    before = snapshot()
    combo = create(client, [first, second])
    assert snapshot() == before
    assert client.delete(f"/api/combinations/{combo['id']}").status_code == 204
    assert snapshot() == before


def test_split_removes_only_the_grouping(client, conn, split):
    combo = create(client, list(split))
    r = client.delete(f"/api/combinations/{combo['id']}")
    assert r.status_code == 204
    assert stored(conn, "combination") == 0 and stored(conn, "combination_dive") == 0
    assert client.get(f"/api/combinations/{combo['id']}").status_code == 404
    assert create(client, list(split))["dive_ids"] == list(split)  # combinable again


def test_split_unknown_is_404(client):
    assert client.delete("/api/combinations/999").status_code == 404


def test_deleting_a_part_s_dive_dissolves_a_two_part_combination(client, conn, split):
    first, second = split
    create(client, [first, second])
    conn.execute("DELETE FROM dive WHERE id = ?", (second,))
    conn.commit()
    assert stored(conn, "combination") == 0 and stored(conn, "combination_dive") == 0


def test_deleting_one_of_three_parts_keeps_the_other_two(client, conn, make_dive, reef):
    ids = [
        make_dive(start_local="2025-03-01T09:00:00", duration_s=600, site_id=reef),
        make_dive(start_local="2025-03-01T09:15:00", duration_s=600, site_id=reef),
        make_dive(start_local="2025-03-01T09:20:00", duration_s=600, site_id=reef),
    ]
    combo = create(client, ids)
    conn.execute("DELETE FROM dive WHERE id = ?", (ids[2],))
    conn.commit()
    assert client.get(f"/api/combinations/{combo['id']}").get_json()["dive_ids"] == ids[:2]


def test_subsurface_export_keeps_the_parts_separate(client, split):
    """ADR 0051: the export is unchanged; the parts export as the dives they are."""
    create(client, list(split))
    root = ET.fromstring(client.get("/export/subsurface.ssrf").data)
    assert sorted(d.get("number") for d in root.iter("dive")) == ["41", "42"]


# ---------------------------------------------------------------- refused


@pytest.mark.parametrize(
    "body", [{}, {"dive_ids": "1,2"}, {"dive_ids": [1, True]}, {"ids": [1, 2]}]
)
def test_bad_bodies_are_400(client, split, body):
    r = client.post("/api/combinations", json=body)
    assert r.status_code == 400 and "error" in r.get_json()


def test_non_json_is_400(client):
    assert client.post("/api/combinations", data="dive_ids=1,2").status_code == 400


def test_needs_two_distinct_dives(client, conn, split):
    first, _ = split
    for ids in ([], [first], [first, first]):
        refused(client, ids, status=400)
    assert stored(conn, "combination") == 0


def test_unknown_dives_are_400_with_missing(client, conn, split):
    body = refused(client, [*split, 999], status=400)
    assert body["missing"] == [999]
    assert stored(conn, "combination") == 0


def test_a_dive_already_combined_is_409(client, conn, split, make_dive, reef):
    first, second = split
    create(client, [first, second])
    third = make_dive(start_local="2025-03-01T09:55:00", duration_s=600, site_id=reef)
    body = refused(client, [second, third])
    assert body["reason"] == "combined" and body["combined"] == [second]
    assert stored(conn, "combination") == 1


# ---------------------------------------------------------------- more than two logs


def test_a_combined_dive_takes_another_log(client, conn, split, make_dive, reef):
    """A dive with several surfacings: 41 + 42 combined, then 43 (2 min after 42) joins them."""
    first, second = split
    create(client, [first, second])
    third = make_dive(
        dive_number=43, start_local="2025-03-01T09:55:00", duration_s=600, site_id=reef
    )
    combo = create(client, [first, second, third])
    assert combo["dive_ids"] == [first, second, third]
    assert combo["duration_s"] == 1800 + 1200 + 600
    # the pair is replaced by the three, not kept beside them
    assert stored(conn, "combination") == 1 and stored(conn, "combination_dive") == 3


def test_two_combined_dives_become_one(client, conn, make_dive, reef):
    """Four logs 2 min apart, combined in pairs by the hints, then the two pairs together."""
    ids = [
        make_dive(start_local=f"2025-03-01T09:{m:02d}:00", duration_s=600, site_id=reef)
        for m in (0, 12, 24, 36)
    ]
    create(client, ids[:2])
    create(client, ids[2:])
    combo = create(client, ids)
    assert combo["dive_ids"] == ids
    assert stored(conn, "combination") == 1 and stored(conn, "combination_dive") == 4


def test_combining_one_combined_dive_alone_is_409(client, split):
    first, second = split
    combo = create(client, [first, second])
    body = refused(client, [first, second])
    assert body["reason"] == "combined" and "already one combined dive" in body["error"]
    assert client.get(f"/api/combinations/{combo['id']}").get_json() == combo


def test_a_combined_dive_and_a_log_10_minutes_later_are_409(client, conn, split, make_dive, reef):
    """Extending follows the rule for one dive; the refused request leaves the old one as it was."""
    first, second = split
    combo = create(client, [first, second])
    late = make_dive(start_local="2025-03-01T10:03:00", duration_s=600, site_id=reef)
    body = refused(client, [first, second, late])
    assert body["reason"] == "gap"
    assert client.get(f"/api/combinations/{combo['id']}").get_json() == combo
    assert stored(conn, "combination") == 1 and stored(conn, "combination_dive") == 2


def test_logs_10_minutes_apart_are_two_dives(client, conn, make_dive, reef):
    from thermocline.logbook import combinations

    assert combinations.COMBINE_GAP_S == 600  # the one threshold (hint and API share it)
    a = make_dive(start_local="2025-03-01T09:00:00", duration_s=1800, site_id=reef)
    b = make_dive(start_local="2025-03-01T09:40:00", duration_s=600, site_id=reef)  # 10 min
    body = refused(client, [a, b])
    assert body["reason"] == "gap"
    assert "10 min" in body["error"]
    assert stored(conn, "combination") == 0


def test_just_under_10_minutes_apart_is_one_dive(client, make_dive, reef):
    a = make_dive(start_local="2025-03-01T09:00:00", duration_s=1800, site_id=reef)
    b = make_dive(start_local="2025-03-01T09:39:59", duration_s=600, site_id=reef)
    create(client, [a, b])


def test_different_days_are_refused(client, make_dive, reef):
    a = make_dive(start_local="2025-03-01T09:00:00", duration_s=1800, site_id=reef)
    b = make_dive(start_local="2025-03-02T09:00:00", duration_s=1800, site_id=reef)
    assert refused(client, [a, b])["reason"] == "gap"


def test_different_sites_are_409(client, conn, make_dive, make_site, reef):
    other = make_site(name="Bari Reef", lat=12.16, lon=-68.28)
    a = make_dive(start_local="2025-03-01T09:00:00", duration_s=1800, site_id=reef)
    b = make_dive(start_local="2025-03-01T09:33:00", duration_s=600, site_id=other)
    body = refused(client, [a, b])
    assert body["reason"] == "site" and "site" in body["error"]
    assert stored(conn, "combination") == 0


def test_a_placed_and_an_unplaced_log_are_409(client, make_dive, reef):
    a = make_dive(start_local="2025-03-01T09:00:00", duration_s=1800, site_id=reef)
    b = make_dive(start_local="2025-03-01T09:33:00", duration_s=600)
    assert refused(client, [a, b])["reason"] == "site"


def test_different_trips_are_409(client, split):
    first, second = split
    client.post("/api/trips", json={"name": "Bonaire", "dive_ids": [first]})
    body = refused(client, [first, second])
    assert body["reason"] == "trip" and "trip" in body["error"]
    client.post("/api/trips", json={"name": "Curaçao", "dive_ids": [second]})
    assert refused(client, [first, second])["reason"] == "trip"


def test_one_trip_is_fine(client, split):
    client.post("/api/trips", json={"name": "Bonaire", "dive_ids": list(split)})
    create(client, list(split))


def test_different_courses_are_409(client, split):
    first, second = split
    client.post("/api/courses", json={"name": "Open Water Diver", "dive_ids": [first]})
    body = refused(client, [first, second])
    assert body["reason"] == "course" and "course" in body["error"]


def test_one_course_is_fine(client, split):
    client.post("/api/courses", json={"name": "Open Water Diver", "dive_ids": list(split)})
    create(client, list(split))
