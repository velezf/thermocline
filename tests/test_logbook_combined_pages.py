"""Combined dives on the logbook pages (ADR 0051): one row and one card per combination, the
per-session view, the part sheets' link, counts, and the "Combine?" hint."""

import json
import re

import pytest

STEP_S = 10


def page(client, url, status=200):
    r = client.get(url)
    assert r.status_code == status, url
    return r.get_data(as_text=True)


def json_script(body, element_id):
    m = re.search(
        rf'<script type="application/json" id="{element_id}">(.*?)</script>', body, re.DOTALL
    )
    assert m, f"no #{element_id} JSON script"
    return json.loads(m.group(1))


def combine(client, ids):
    r = client.post("/api/combinations", json={"dive_ids": ids})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]


def row_tag(body, dive_id):
    m = re.search(rf'<tr[^>]*data-id="{dive_id}"[^>]*>', body)
    return m.group(0) if m else None


def data_rows(body):
    """The logbook's rows: one per single dive or combination (not headers or hints)."""
    return re.findall(r'<tr[^>]*\bdata-id="(\d+)"', body)


def hints(body):
    return re.findall(r'<tr class="combine-hint[^"]*"[^>]*>.*?</tr>', body, re.DOTALL)


@pytest.fixture
def log(make_site, make_dive):
    """A dive split in two (41, 42), the same day's second dive (43) and one unplaced dive."""
    site = make_site(name="Salt Pier", lat=12.0833, lon=-68.2833, kind="shore")
    first = make_dive(
        dive_number=41,
        start_local="2025-03-01T09:00:00",
        duration_s=1800,
        site_id=site,
        max_depth_m=14.2,
        min_temp_c=27.0,
        max_temp_c=28.0,
        computer_vendor="Shearwater",
        computer_model="Peregrine",
        computer_serial="AAA111",
        tags="macro",
        buddy="Sam Reyes",
        title="Tarpon run",
    )
    second = make_dive(
        dive_number=42,
        start_local="2025-03-01T09:33:00",
        duration_s=1200,
        site_id=site,
        max_depth_m=22.5,
        min_temp_c=26.5,
        max_temp_c=27.5,
        computer_vendor="Shearwater",
        computer_model="Peregrine",
        computer_serial="AAA111",
        tags="Macro, seahorse",
        rating=4,
    )
    third = make_dive(
        dive_number=43,
        start_local="2025-03-01T11:30:00",
        duration_s=2700,
        site_id=site,
        max_depth_m=12.0,
        min_temp_c=27.0,
    )
    loose = make_dive(dive_number=44, start_local="2025-03-08T10:00:00", duration_s=1800)
    return {"site": site, "first": first, "second": second, "third": third, "loose": loose}


def add_samples(conn, dive_id, depths):
    conn.executemany(
        "INSERT INTO sample (user_id, dive_id, t_s, depth_m) VALUES (1, ?, ?, ?)",
        [(dive_id, i * STEP_S, d) for i, d in enumerate(depths)],
    )
    conn.commit()


# ---------------------------------------------------------------- the logbook list


def test_a_combination_is_one_logbook_row(client, log):
    cid = combine(client, [log["first"], log["second"]])
    body = page(client, "/logbook")
    rows = data_rows(body)
    assert len(rows) == 3  # 41 + 42, 43, 44
    assert str(log["second"]) not in rows  # the second part has no row of its own
    row = row_tag(body, log["first"])
    assert 'class="combined"' in row or 'combined"' in row
    assert f'data-href="/combinations/{cid}"' in row
    assert f'data-parts="{log["first"]},{log["second"]}"' in row
    assert 'data-duration="3000"' in row  # 50 min: the union, not 53 min of clock time
    assert 'data-depth="22.5"' in row  # the deepest part
    full = re.search(rf'<tr[^>]*data-id="{log["first"]}"[^>]*>.*?</tr>', body, re.DOTALL).group(0)
    assert re.search(r">41</a>\s*\+\s*<a[^>]*>42<|41 \+ 42", full)
    assert f'href="/combinations/{cid}"' in full
    assert "Sat 1 Mar 2025" in full and "09:00" in full  # the first part's start
    assert "50 min" in full
    assert 'data-si="26.5"' in full  # the coldest part
    assert re.findall(r'data-tag="([^"]+)"', full) == ["macro", "seahorse"]  # every part's tags
    assert 'aria-label="4 of 5"' in full  # the first part's rating that has one


def test_a_combined_row_is_found_by_every_part_s_text(client, log):
    combine(client, [log["first"], log["second"]])
    row = row_tag(page(client, "/logbook"), log["first"])
    for text in ("Tarpon run", "Sam Reyes", "seahorse", "Salt Pier", "41", "42"):
        assert text in row, text


def test_a_combined_row_selects_every_part(client, log):
    combine(client, [log["first"], log["second"]])
    full = re.search(
        rf'<tr[^>]*data-id="{log["first"]}"[^>]*>.*?</tr>', page(client, "/logbook"), re.DOTALL
    ).group(0)
    pick = re.search(r'<input type="checkbox" class="pick"[^>]*>', full).group(0)
    assert f'data-id="{log["first"]}"' in pick


def test_logbook_totals_count_a_combination_once(client, log):
    cid = combine(client, [log["first"], log["second"]])
    body = page(client, "/logbook")
    assert 'data-total="dives">3<' in body
    assert 'data-total="bottom">2:05<' in body  # 50 (union) + 45 + 30 min
    deepest = re.search(r'data-total="deepest">(.*?)</dd>', body, re.DOTALL).group(1)
    assert f'href="/combinations/{cid}"' in deepest and 'data-si="22.5"' in deepest


def test_a_combination_sits_in_its_trip_and_course_as_one_row(client, log):
    client.post(
        "/api/trips",
        json={"name": "Bonaire 2025", "dive_ids": [log["first"], log["second"], log["third"]]},
    )
    client.post(
        "/api/courses",
        json={"name": "Advanced Open Water Diver", "dive_ids": [log["first"], log["second"]]},
    )
    combine(client, [log["first"], log["second"]])
    body = page(client, "/logbook")
    trip = re.search(r'<tr class="trip-row"[^>]*>.*?</tr>', body, re.DOTALL).group(0)
    assert "2 dives" in trip  # 41 + 42 and 43
    course = re.search(r'<tr class="course-row"[^>]*>.*?</tr>', body, re.DOTALL).group(0)
    assert "1 dive<" in course or "1 dive " in course
    row = row_tag(body, log["first"])
    assert "in-course" in row and "combined" in row and "data-trip-run" in row and "data-run" in row
    assert "bonaire 2025" in row.lower() and "advanced open water diver" in row.lower()


def test_logbook_offers_combine_in_the_batch_bar(client, log):
    bar = re.search(
        r'<div class="batch-bar[^"]*" id="batch-bar".*?</div>', page(client, "/logbook"), re.DOTALL
    )
    assert bar and 'id="batch-combine"' in bar.group(0)


def test_single_dive_rows_are_unchanged(client, log):
    body = page(client, "/logbook")
    assert len(data_rows(body)) == 4
    assert 'data-href="/combinations/' not in body and "data-parts=" not in body


# ---------------------------------------------------------------- the "Combine?" hint


def test_hint_between_consecutive_dives_less_than_10_minutes_apart(client, log):
    body = page(client, "/logbook")
    found = hints(body)
    assert len(found) == 1  # 41 and 42 (3 min apart); 42 and 43 are 1 h 37 min apart
    hint = found[0]
    assert f'data-ids="{log["first"]},{log["second"]}"' in hint
    assert "Combine?" in hint and "3 min" in hint
    # between the two rows: newest first, so 42, the hint, then 41
    pos = body.index
    assert (
        pos(f'data-id="{log["second"]}"')
        < pos('class="combine-hint')
        < pos(f'data-id="{log["first"]}"')
    )


def test_hint_for_overlapping_logs(client, make_site, make_dive):
    site = make_site()
    make_dive(
        start_local="2025-03-01T10:00:00", duration_s=3000, site_id=site, computer_serial="AAA111"
    )
    make_dive(
        start_local="2025-03-01T10:02:00", duration_s=3000, site_id=site, computer_serial="BBB222"
    )
    found = hints(page(client, "/logbook"))
    assert len(found) == 1 and "overlap" in found[0]


def test_no_hint_at_10_minutes_or_more(client, make_site, make_dive):
    site = make_site()
    make_dive(start_local="2025-03-01T09:00:00", duration_s=1800, site_id=site)
    make_dive(start_local="2025-03-01T09:40:00", duration_s=600, site_id=site)
    assert hints(page(client, "/logbook")) == []


def test_no_hint_across_sites_or_trips(client, conn, make_site, make_dive):
    a_site, b_site = make_site(name="A"), make_site(name="B")
    a = make_dive(start_local="2025-03-01T09:00:00", duration_s=1800, site_id=a_site)
    make_dive(start_local="2025-03-01T09:33:00", duration_s=600, site_id=b_site)
    assert hints(page(client, "/logbook")) == []
    conn.execute("UPDATE dive SET site_id = ?", (a_site,))
    conn.commit()
    client.post("/api/trips", json={"name": "Bonaire", "dive_ids": [a]})
    assert hints(page(client, "/logbook")) == []


def test_hint_for_two_unplaced_logs(client, make_dive):
    make_dive(start_local="2025-03-01T09:00:00", duration_s=1800)
    make_dive(start_local="2025-03-01T09:33:00", duration_s=600)
    assert len(hints(page(client, "/logbook"))) == 1


def test_no_hint_once_combined(client, log):
    combine(client, [log["first"], log["second"]])
    assert hints(page(client, "/logbook")) == []


@pytest.fixture
def surfacings(make_site, make_dive):
    """One dive in four logs, each starting 2 min after the one before ends (Nos. 1-4)."""
    site = make_site(name="Angel City")
    return [
        make_dive(
            dive_number=n,
            start_local=f"2025-06-20T14:{12 * (n - 1):02d}:00",
            duration_s=600,
            site_id=site,
        )
        for n in (1, 2, 3, 4)
    ]


def test_hint_between_a_combined_dive_and_the_next_log(client, surfacings):
    a, b, c, _ = surfacings
    combine(client, [a, b])
    found = hints(page(client, "/logbook"))
    assert len(found) == 2  # "1 + 2" and 3, then 3 and 4
    hint = next(h for h in found if f'data-ids="{a},{b},{c}"' in h)
    assert "No. 1 + 2 and No. 3: 2 min apart" in hint
    assert f'data-between="{c},{a}"' in hint  # the two rows' ids, newer first


def test_hint_between_two_combined_dives(client, surfacings):
    a, b, c, d = surfacings
    combine(client, [a, b])
    combine(client, [c, d])
    found = hints(page(client, "/logbook"))
    assert len(found) == 1
    assert f'data-ids="{a},{b},{c},{d}"' in found[0]
    assert "No. 1 + 2 and No. 3 + 4" in found[0]


def test_the_hint_s_logs_combine_into_one_row(client, surfacings):
    a, b, c, d = surfacings
    combine(client, [a, b])
    combine(client, [c, d])
    ids = re.search(r'data-ids="([\d,]+)"', hints(page(client, "/logbook"))[0]).group(1)
    combine(client, [int(i) for i in ids.split(",")])
    body = page(client, "/logbook")
    assert data_rows(body) == [str(a)] and hints(body) == []
    assert ">1–4</a>" in body


def test_three_or_more_logs_numbered_in_a_row_show_as_a_range(client, surfacings):
    """Four numbers joined by "+" widened the No. column and wrapped every row; a range does
    not."""
    a, b, c, _ = surfacings
    combine(client, [a, b, c])
    body = page(client, "/logbook")
    assert ">1–3</a>" in body
    assert "No. 1–3 and No. 4: 2 min apart" in body
    assert "No. 1–3" in page(client, f"/dives/{a}")  # the part's sheet names it the same way


def test_a_pair_or_a_gap_in_the_numbers_keeps_the_plus_form(client, make_site, make_dive):
    site = make_site()
    numbers = (7, 9, 10, 11, 12)
    ids = [
        make_dive(
            dive_number=n,
            start_local=f"2025-03-01T09:{12 * i:02d}:00",
            duration_s=600,
            site_id=site,
        )
        for i, n in enumerate(numbers)
    ]
    combine(client, ids[:3])  # 7, 9, 10
    combine(client, ids[3:])  # 11, 12
    body = page(client, "/logbook")
    assert ">7 + 9 + 10</a>" in body and ">11 + 12</a>" in body


# ---------------------------------------------------------------- the combined view


def test_combined_view_shows_each_session_from_its_computer(client, conn, log):
    conn.execute(
        "UPDATE dive SET computer_vendor = 'Garmin', computer_model = 'Descent Mk3', "
        "computer_serial = 'BBB222' WHERE id = ?",
        (log["second"],),
    )
    conn.commit()
    add_samples(conn, log["first"], [0, 5, 14.2, 3, 0])
    add_samples(conn, log["second"], [0, 22.5, 0])
    cid = combine(client, [log["first"], log["second"]])
    body = page(client, f"/combinations/{cid}")
    assert "41 + 42" in body
    assert "Sat 1 Mar 2025" in body and "Salt Pier" in body
    sessions = re.findall(r'<section class="session"[^>]*>.*?</section>', body, re.DOTALL)
    assert len(sessions) == 2
    one, two = sessions
    assert "Shearwater Peregrine" in one and "AAA111" in one and "09:00" in one and "30 min" in one
    assert 'data-si="14.2"' in one and f'href="/dives/{log["first"]}"' in one
    assert "Garmin Descent Mk3" in two and "BBB222" in two and "09:33" in two and "20 min" in two
    assert 'data-si="22.5"' in two and f'href="/dives/{log["second"]}"' in two
    assert len(re.findall(r'class="profile-chart"[^>]*data-dive-id="\d+"', body)) == 2
    samples = json_script(body, "session-samples")
    assert [s["depth_m"] for s in samples[str(log["first"])]] == [0, 5, 14.2, 3, 0]
    assert [s["depth_m"] for s in samples[str(log["second"])]] == [0, 22.5, 0]
    assert "2 logs from 2 computers" in body
    assert "50 min" in body  # the whole dive: the union of the sessions
    assert "js/logbook/combination.js" in body


def test_combined_view_shows_the_time_between_sessions(client, log):
    cid = combine(client, [log["first"], log["second"]])
    body = page(client, f"/combinations/{cid}")
    assert "3 min at the surface" in body
    assert "2 logs" in body and "computers" not in body  # one computer: a split dive


def test_combined_view_shows_an_overlap(client, make_site, make_dive):
    site = make_site()
    a = make_dive(
        start_local="2025-03-01T10:00:00", duration_s=3000, site_id=site, computer_serial="AAA111"
    )
    b = make_dive(
        start_local="2025-03-01T10:02:00", duration_s=3000, site_id=site, computer_serial="BBB222"
    )
    body = page(client, f"/combinations/{combine(client, [a, b])}")
    assert "overlaps" in body and "48 min" in body


def test_combined_view_offers_split_and_links_conditions(client, log):
    cid = combine(client, [log["first"], log["second"]])
    body = page(client, f"/combinations/{cid}")
    assert 'data-action="split"' in body
    assert f'data-url="/api/combinations/{cid}"' in body
    assert f'href="/dives/{log["first"]}#conditions"' in body


def test_combined_view_404(client):
    page(client, "/combinations/999", status=404)


def test_combined_view_says_when_parts_no_longer_share_a_site(client, conn, log, make_site):
    cid = combine(client, [log["first"], log["second"]])
    other = make_site(name="Bari Reef", lat=12.16, lon=-68.28)
    conn.execute("UPDATE dive SET site_id = ? WHERE id = ?", (other, log["second"]))
    conn.commit()
    body = page(client, f"/combinations/{cid}")
    assert 'class="combined-problem' in body and "site" in body


# ---------------------------------------------------------------- part sheets


def test_each_part_s_sheet_links_the_combined_view(client, log):
    cid = combine(client, [log["first"], log["second"]])
    for part in (log["first"], log["second"]):
        body = page(client, f"/dives/{part}")
        assert f'href="/combinations/{cid}"' in body and "41 + 42" in body
    assert "/combinations/" not in page(client, f"/dives/{log['third']}")


# ---------------------------------------------------------------- counts on other pages


def test_trip_pages_count_a_combination_once(client, log):
    ids = [log["first"], log["second"], log["third"]]
    tid = client.post("/api/trips", json={"name": "Bonaire 2025", "dive_ids": ids}).get_json()["id"]
    cid = combine(client, [log["first"], log["second"]])
    assert "2 dives" in page(client, "/trips")
    body = page(client, f"/trips/{tid}")
    assert "2 dives" in body and "1:35 underwater" in body  # 50 + 45 min
    cards = re.findall(r'<a class="dive-card[^"]*" href="([^"]+)"', body)
    assert cards == [f"/combinations/{cid}", f"/dives/{log['third']}"]
    assert json_script(body, "trip-data")["dive_ids"] == ids  # membership stays per dive


def test_course_pages_count_a_combination_once(client, log):
    ids = [log["first"], log["second"], log["third"]]
    course = client.post(
        "/api/courses", json={"name": "Open Water Diver", "dive_ids": ids}
    ).get_json()
    cid = combine(client, [log["first"], log["second"]])
    assert "2 dives" in page(client, "/courses")
    body = page(client, f"/courses/{course['id']}")
    assert "2 dives" in body and "1:35 underwater" in body
    cards = re.findall(r'<a class="dive-card[^"]*" href="([^"]+)"', body)
    assert cards == [f"/combinations/{cid}", f"/dives/{log['third']}"]


def test_combined_card_shows_both_numbers_and_the_union(client, log):
    tid = client.post(
        "/api/trips", json={"name": "Bonaire 2025", "dive_ids": [log["first"], log["second"]]}
    ).get_json()["id"]
    combine(client, [log["first"], log["second"]])
    card = re.search(
        r'<a class="dive-card[^"]*" href="/combinations/.*?</a>',
        page(client, f"/trips/{tid}"),
        re.DOTALL,
    ).group(0)
    assert "41 + 42" in card and "50 min" in card and 'data-si="22.5"' in card


def test_sites_page_counts_a_combination_once(client, conn, log):
    conn.execute("UPDATE site SET area = 'Bonaire', country = 'Netherlands'")
    conn.commit()
    combine(client, [log["first"], log["second"]])
    body = page(client, "/sites")
    assert re.search(r'title="These dives in the logbook">2</a>', body)
    assert "1 site · 2 dives" in body


def test_hint_inside_a_course_carries_the_course_rule(client, log):
    client.post("/api/courses", json={"name": "DSMB", "dive_ids": [log["first"], log["second"]]})
    hint = re.search(r'<tr class="combine-hint[^"]*"[^>]*>', page(client, "/logbook")).group(0)
    assert "in-course" in hint and "data-run=" in hint


def test_combined_view_conditions_note_says_whether_the_first_log_has_one(client, conn, log):
    cid = combine(client, [log["first"], log["second"]])
    note = re.search(
        r'<p class="combined-conditions">(.*?)</p>', page(client, f"/combinations/{cid}"), re.DOTALL
    )
    assert note and "None is captured" in note.group(1)
    conn.execute(
        "INSERT INTO conditions_snapshot (user_id, dive_id, sst_c) VALUES (1, ?, 27.1)",
        (log["first"],),
    )
    conn.commit()
    note = re.search(
        r'<p class="combined-conditions">(.*?)</p>', page(client, f"/combinations/{cid}"), re.DOTALL
    )
    assert "The first log's is on" in note.group(1) and "sheet</a>." in note.group(1)


def test_a_part_entered_by_hand_says_so_on_the_combined_view(client, make_site, make_dive):
    # A dive entered by hand (ADR 0052) has no computer: "Entered by hand", not "Computer not
    # recorded", which reads like missing data.
    reef = make_site(name="Reef", lat=19.3, lon=-81.4)
    logged = make_dive(
        site_id=reef,
        start_local="2025-03-01T09:00:00",
        duration_s=1800,
        computer_vendor="Shearwater",
        computer_model="Peregrine",
    )
    by_hand = client.post(
        "/api/dives",
        json={
            "start_local": "2025-03-01T09:33",
            "duration_s": 900,
            "max_depth_m": 8,
            "site_id": reef,
        },
    ).get_json()["id"]
    combo = client.post("/api/combinations", json={"dive_ids": [logged, by_hand]}).get_json()["id"]
    page = client.get(f"/combinations/{combo}").get_data(as_text=True)
    assert "Shearwater Peregrine" in page
    assert "Entered by hand" in page and "Computer not recorded" not in page
