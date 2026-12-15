"""Dives done together (ADRs 0057, 0066): what is suggested, to whom, and what saying yes shows.

A (1) and B (2) are buddies; C (3) is A's buddy only; D (4) is nobody's.
"""

from __future__ import annotations

import pytest

A, B, C, D = 1, 2, 3, 4
PIER, NEAR, FAR, HIDDEN = 1, 2, 3, 4


@pytest.fixture
def water(app, conn):
    conn.executescript(
        """
        UPDATE user SET name = 'Ana' WHERE id = 1;
        INSERT INTO user (id, name) VALUES (2, 'Ben'), (3, 'Cleo'), (4, 'Dev');
        INSERT INTO buddy (user_a, user_b, requested_by, status)
            VALUES (1, 2, 1, 'accepted'), (1, 3, 1, 'accepted'), (2, 4, 2, 'pending');
        INSERT INTO site (id, name, lat, lon, created_by, visibility) VALUES
            (1, 'Salt Pier', 12.0836, -68.2828, 1, 'shared'),
            (2, 'Pier, north side', 12.0856, -68.2828, 2, 'shared'),   -- 222 m away
            (3, 'Next reef', 12.0876, -68.2828, 2, 'shared'),          -- 445 m away
            (4, 'Ben''s hideout', 12.0836, -68.2828, 2, 'private');
        """
    )
    conn.commit()
    return conn


@pytest.fixture
def log(water):
    """Add a dive: ``log(B, "10:05", minutes=40, site=PIER)``; returns its id."""
    made = {"n": 0}

    def _log(who, at, minutes=40, site=PIER, audience="buddies", day="2026-06-01"):
        made["n"] += 1
        cur = water.execute(
            "INSERT INTO dive (user_id, fingerprint, start_local, duration_s, max_depth_m, site_id,"
            " audience, dive_number, title) VALUES (?, ?, ?, ?, 18, ?, ?, ?, ?)",
            (
                *(who, f"t:{made['n']}", f"{day}T{at}:00", minutes and minutes * 60, site),
                *(audience, made["n"], f"title-{made['n']}"),
            ),
        )
        water.executemany(
            "INSERT INTO sample (dive_id, user_id, t_s, depth_m, pressure_bar) VALUES (?, ?, ?, ?, 207.125)",
            [(cur.lastrowid, who, 0, 0.0), (cur.lastrowid, who, 600, 18.0 + made["n"] * 0.137)],
        )
        water.commit()
        return cur.lastrowid

    return _log


@pytest.fixture
def as_(app):
    class Client:
        def __init__(self, who):
            self.who, self.client = who, app.test_client()

        def __getattr__(self, method):
            def call(*args, **kw):
                app.config["LOCAL_ACCOUNT"] = self.who
                return getattr(self.client, method)(*args, **kw)

            return call

    return Client


def seen(client, dive_id) -> list[tuple]:
    r = client.get(f"/api/dives/{dive_id}/together")
    assert r.status_code == 200
    return [(p["name"], p["dive_id"], p["state"]) for p in r.get_json()]


def say(client, mine, theirs, together=True):
    return client.post(
        f"/api/dives/{mine}/together", json={"dive_id": theirs, "together": together}
    )


def text(resp) -> str:
    return resp.get_data(as_text=True)


# --- what is suggested --------------------------------------------------------------------


def test_each_diver_is_asked_about_the_others_dive(as_, log):
    a, b = log(A, "10:00"), log(B, "10:05")
    assert seen(as_(A), a) == [("Ben", b, "suggested")]
    assert seen(as_(B), b) == [("Ana", a, "suggested")]


@pytest.mark.parametrize(
    "why, theirs",
    [
        ("started 21 minutes later", {"at": "10:21"}),
        ("started 21 minutes earlier", {"at": "09:39"}),
        ("was over before mine began", {"at": "09:45", "minutes": 10}),
        ("another day", {"at": "10:00", "day": "2026-06-02"}),
        ("a site 445 m away", {"at": "10:00", "site": FAR}),
        ("has no site", {"at": "10:00", "site": None}),
        ("is private", {"at": "10:00", "audience": "private"}),
        # it would tell the other where the private site is
        ("is at a private site", {"at": "10:00", "site": HIDDEN}),
    ],
)
def test_a_dive_is_not_suggested_when_it(as_, log, why, theirs):
    a, b = log(A, "10:00"), log(B, **theirs)
    assert seen(as_(A), a) == [], why
    assert seen(as_(B), b) == [], why


def test_the_edges_that_still_count(as_, log):
    a = log(A, "10:00")
    b = log(B, "10:20", site=NEAR)  # 20 minutes, 222 m
    assert seen(as_(A), a) == [("Ben", b, "suggested")]


def test_a_dive_of_mine_that_is_private_suggests_nothing(as_, log):
    a, b = log(A, "10:00", audience="private"), log(B, "10:00")
    assert seen(as_(A), a) == [] and seen(as_(B), b) == []


def test_only_buddies_are_suggested(as_, log):
    log(A, "10:00")
    b, c, d = log(B, "10:00"), log(C, "10:00"), log(D, "10:00")
    assert [n for n, *_ in seen(as_(B), b)] == ["Ana"]  # not Cleo: no buddy of his; nor Dev
    assert [n for n, *_ in seen(as_(C), c)] == ["Ana"]
    assert seen(as_(D), d) == []


def test_two_dives_of_one_buddy_suggest_the_closer_one(as_, log):
    a = log(A, "10:00")
    log(B, "09:50", minutes=12)
    near = log(B, "10:04")
    assert seen(as_(A), a) == [("Ben", near, "suggested")]


# --- saying so -----------------------------------------------------------------------------


def test_it_takes_both_to_have_dived_together(as_, log):
    a, b = log(A, "10:00"), log(B, "10:05")
    r = say(as_(A), a, b)
    assert r.status_code == 200 and r.get_json()[0]["state"] == "asked"
    assert seen(as_(B), b) == [("Ana", a, "asking")]
    assert "with Ben" not in text(as_(A).get("/logbook"))
    assert say(as_(B), b, a).get_json()[0]["state"] == "together"
    assert seen(as_(A), a) == [("Ben", b, "together")]
    assert "with Ben" in text(as_(A).get("/logbook"))
    assert "with Ana" in text(as_(B).get("/logbook"))


def test_no_hides_it_for_good_and_the_other_is_not_told(as_, log):
    a, b = log(A, "10:00"), log(B, "10:05")
    assert say(as_(A), a, b, False).get_json() == []
    assert seen(as_(A), a) == []
    assert seen(as_(B), b) == []  # nobody is asked about a dive the other ruled out
    log2 = log(A, "14:00"), log(B, "14:00")
    say(as_(B), log2[1], log2[0])
    say(as_(A), log2[0], log2[1], False)
    assert seen(as_(B), log2[1]) == [("Ana", log2[0], "asked")]


def test_either_one_can_take_their_dive_out(as_, log):
    a, b = log(A, "10:00"), log(B, "10:05")
    say(as_(A), a, b), say(as_(B), b, a)
    say(as_(B), b, a, False)
    assert seen(as_(B), b) == []
    assert "with Ben" not in text(as_(A).get("/logbook"))


def test_three_divers_agree_in_pairs(as_, log):
    """Ana dived with both; Ben and Cleo aren't buddies, so neither is shown the other."""
    a, b, c = log(A, "10:00"), log(B, "10:01"), log(C, "10:02")
    for mine, theirs, who, other in ((a, b, A, B), (a, c, A, C)):
        say(as_(who), mine, theirs), say(as_(other), theirs, mine)
    assert [n for n, *_ in seen(as_(A), a)] == ["Ben", "Cleo"]
    assert [n for n, *_ in seen(as_(B), b)] == ["Ana"]
    assert "Cleo" not in text(as_(B).get(f"/dives/{b}"))


def test_only_a_dive_that_is_offered_can_be_answered(as_, log):
    """Any other id answers as one that doesn't exist: no probing for other people's dives."""
    a, b = log(A, "10:00"), log(B, "15:00")
    offered = log(C, "10:00")  # there is something to answer, so a loose check would accept any id
    stranger, secret = log(D, "10:00"), log(B, "10:00", audience="private")
    missing = say(as_(A), a, 99999)
    assert missing.status_code == 404
    for other in (b, stranger, secret, a):
        r = say(as_(A), a, other)
        assert (r.status_code, r.get_data()) == (404, missing.get_data()), other
    assert seen(as_(A), a) == [("Cleo", offered, "suggested")]


def test_a_depth_line_is_read_only_while_the_dive_is_shared(app, as_, log):
    from flask import g

    from thermocline.buddies import access

    shared, secret, stranger = log(B, "10:00"), log(B, "12:00", audience="private"), log(D, "10:00")
    with app.test_request_context():
        g.account = {"id": A}
        assert len(access.depths(B, shared)) == 2
        assert access.depths(B, secret) == [] and access.depths(D, stranger) == []


def test_nobody_answers_with_someone_elses_dive(as_, log):
    a, b = log(A, "10:00"), log(B, "10:05")
    assert say(as_(A), b, a).status_code == 404
    assert as_(A).get(f"/api/dives/{b}/together").status_code == 404


@pytest.mark.parametrize("body", [{}, {"dive_id": 1}, {"dive_id": "1", "together": True}, {"x": 1}])
def test_bodies_that_make_no_sense(as_, log, body):
    assert as_(A).post(f"/api/dives/{log(A, '10:00')}/together", json=body).status_code == 400


# --- afterwards ---------------------------------------------------------------------------


@pytest.fixture
def together(as_, log):
    a, b = log(A, "10:00"), log(B, "10:05")
    say(as_(A), a, b), say(as_(B), b, a)
    return a, b


def test_the_sheet_names_the_buddy_links_the_dive_and_carries_its_depths(as_, together):
    a, b = together
    page = text(as_(A).get(f"/dives/{a}"))
    assert f'href="/buddies/{B}/dives/{b}"' in page and "18.274" in page  # their deepest sample
    assert '"t_s": 900' in page or '"t_s":900' in page  # 600 s into a dive that began 300 s later
    assert "207.125" not in page.split('id="together-data"')[1].split("</script>")[0]
    theirs = text(as_(A).get(f"/buddies/{B}/dives/{b}"))
    assert f'href="/dives/{a}"' in theirs and "together" in theirs


@pytest.mark.parametrize("how", ["private", "ended"])
def test_hiding_the_dive_keeps_only_the_name(as_, together, how):
    a, b = together
    if how == "private":
        as_(B).patch(f"/api/dives/{b}", json={"audience": "private"})
    else:
        as_(B).delete(f"/api/buddies/{A}")
    assert seen(as_(A), a) == [("Ben", None, "together")]
    page = text(as_(A).get(f"/dives/{a}"))
    assert "Ben" in page and f"/buddies/{B}/dives" not in page and "18.274" not in page


@pytest.mark.parametrize("how", ["private", "ended"])
def test_a_question_goes_away_with_the_dive(as_, log, how):
    a, b = log(A, "10:00"), log(B, "10:05")
    say(as_(B), b, a)
    if how == "private":
        as_(B).patch(f"/api/dives/{b}", json={"audience": "private"})
    else:
        as_(B).delete(f"/api/buddies/{A}")
    assert seen(as_(A), a) == []


def test_moving_a_dive_to_the_right_site_brings_the_suggestion(as_, log):
    a, b = log(A, "10:00"), log(B, "10:05", site=None)
    assert seen(as_(A), a) == []
    assert as_(B).post(f"/api/dives/{b}/site", json={"site_id": PIER}).status_code == 200
    assert seen(as_(A), a) == [("Ben", b, "suggested")]


def test_a_combined_dive_is_one_dive(as_, log):
    """Ana's computer split the dive in two; Ben's didn't (ADR 0051)."""
    a1, a2 = log(A, "10:00", minutes=10), log(A, "10:13", minutes=30)
    b = log(B, "10:02", minutes=42)
    made = as_(A).post("/api/combinations", json={"dive_ids": [a1, a2]})
    assert made.status_code == 201
    assert seen(as_(B), b) == [("Ana", a1, "suggested")]
    say(as_(B), b, a1)
    assert seen(as_(A), a2) == [("Ben", b, "asking")]  # the same answer on either log's sheet
    say(as_(A), a2, b)
    assert seen(as_(A), a1) == seen(as_(A), a2) == [("Ben", b, "together")]
    assert seen(as_(B), b) == [("Ana", a1, "together")]
    assert text(as_(A).get("/logbook")).count("with Ben") == 1
    assert "Ben" in text(as_(A).get(f"/combinations/{made.get_json()['id']}"))


def test_deleting_a_dive_takes_its_answers_with_it(as_, water, together):
    water.execute("DELETE FROM dive WHERE id = ?", (together[0],))
    water.commit()
    assert water.execute("SELECT count(*) FROM dived_with").fetchone()[0] == 0
    assert seen(as_(B), together[1]) == []


# --- pages --------------------------------------------------------------------------------


def test_the_buddies_page_gathers_the_questions(as_, log):
    a, b = log(A, "10:00"), log(B, "10:05")
    page = text(as_(A).get("/buddies"))
    assert "Dived together?" in page
    assert f'data-dive="{a}"' in page and f'data-other="{b}"' in page
    say(as_(A), a, b)
    assert f'data-other="{b}"' not in text(as_(A).get("/buddies"))  # answered


def test_the_logbook_and_the_sheet_ask(as_, log):
    a, b = log(A, "10:00"), log(B, "10:05")
    assert f'href="/dives/{a}#together"' in text(as_(A).get("/logbook"))
    page = text(as_(A).get(f"/dives/{a}"))
    assert 'id="together"' in page and f'data-other="{b}"' in page


def test_my_data_names_no_one_i_dived_with(as_, together, tmp_path):
    import sqlite3

    path = tmp_path / "mine.sqlite3"
    path.write_bytes(as_(A).get("/data/thermocline.sqlite3").data)
    copy = sqlite3.connect(path)
    assert copy.execute("SELECT count(*) FROM dived_with").fetchone()[0] == 0
    assert copy.execute("SELECT count(*) FROM dive").fetchone()[0] == 1
