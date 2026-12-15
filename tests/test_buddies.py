"""Buddies (ADR 0057): who may see whose dives, and exactly what they see.

Three accounts: A (1) owns the dives, B (2) is or becomes A's buddy, C (3) never does.
"""

from __future__ import annotations

import fitfile
import pytest
from test_import_garmin import upload
from test_import_service import needs_libdc

A, B, C = 1, 2, 3
HIDDEN = "HIDDEN-5ad1"  # on A's rows, in every field a buddy must never see
JOURNAL = "JOURNAL-77c2"


@pytest.fixture
def people(app, conn):
    conn.executescript(
        f"""
        UPDATE user SET name = 'Ana' WHERE id = 1;
        INSERT INTO user (id, name) VALUES (2, 'Ben'), (3, 'Cleo');
        INSERT INTO site (id, name, lat, lon, created_by, area)
            VALUES (1, 'Salt Pier', 12.0836, -68.2828, 1, 'Bonaire');
        INSERT INTO site (id, name, lat, lon, created_by, visibility, area)
            VALUES (2, '{HIDDEN} hideout', 12.3456, -68.4321, 1, 'private', '{HIDDEN} bay');
        INSERT INTO trip (id, user_id, name, audience) VALUES (1, 1, '{HIDDEN} trip', 'private');
        INSERT INTO dive (id, user_id, fingerprint, start_local, duration_s, max_depth_m, avg_depth_m,
                          min_temp_c, max_temp_c, site_id, trip_id, title, journal, buddy, divemaster,
                          suit, tank, tags, rating, dive_number, computer_serial, source_site,
                          gps_lat, gps_lon, audience)
            VALUES (1, 1, '{HIDDEN}:1', '2026-06-01T10:00:00', 1800, 18.5, 9, 26, 28, 1, 1, 'Night pier',
                    '{JOURNAL}', '{HIDDEN}', '{HIDDEN}', '{HIDDEN}', '{HIDDEN}', '{HIDDEN}', 4, 41,
                    '{HIDDEN}', '{HIDDEN}', 45.6789, 45.6789, 'buddies'),
                   (2, 1, 'a:2', '2026-06-02T10:00:00', 1200, 12, 6, 26, 28, 1, NULL, '{HIDDEN} private',
                    '', '', '', '', '', '', NULL, 42, '', '', NULL, NULL, 'private'),
                   (3, 1, 'a:3', '2026-06-03T10:00:00', 1500, 15, 7, 26, 28, 2, NULL, 'Secret spot',
                    '', '', '', '', '', '', NULL, 43, '', '', NULL, NULL, 'buddies');
        INSERT INTO sample (dive_id, user_id, t_s, depth_m, temp_c, pressure_bar)
            VALUES (1, 1, 0, 0, 28, 207.125), (1, 1, 60, 18.5, 26, 198.375);
        INSERT INTO conditions_snapshot (dive_id, user_id, sst_c, wave_height_m, sources_json)
            VALUES (1, 1, 27.4, 0.5, '{{"{HIDDEN}": 1}}');
        """
    )
    conn.commit()
    return conn


@pytest.fixture
def as_(app, people):
    """A test client signed in as the given account."""

    class Client:
        def __init__(self, who):
            self.who, self.client = who, app.test_client()

        def __getattr__(self, method):
            def call(*args, **kw):
                app.config["LOCAL_ACCOUNT"] = self.who
                return getattr(self.client, method)(*args, **kw)

            return call

    return Client


def make_buddies(as_, one=A, other=B):
    assert as_(one).post("/api/buddies", json={"user_id": other}).status_code == 201
    assert as_(other).post(f"/api/buddies/{one}/accept").status_code == 200


def states(client) -> dict:
    return {p["name"]: p["state"] for p in client.get("/api/buddies").get_json()}


def text(resp) -> str:
    return resp.get_data(as_text=True)


# --- asking, answering, ending ------------------------------------------------------------


def test_a_request_waits_until_the_other_accepts(as_):
    a, b = as_(A), as_(B)
    assert states(a) == {"Ben": None, "Cleo": None}
    r = a.post("/api/buddies", json={"user_id": B})
    assert r.status_code == 201 and r.get_json() == {"id": B, "state": "asked"}
    assert states(a)["Ben"] == "asked" and states(b)["Ana"] == "asking"
    assert b.get(f"/buddies/{A}").status_code == 404  # asking shows nothing yet, either way
    assert a.get(f"/buddies/{B}").status_code == 404
    r = b.post(f"/api/buddies/{A}/accept")
    assert r.status_code == 200 and r.get_json() == {"id": A, "state": "buddies"}
    assert states(a)["Ben"] == states(b)["Ana"] == "buddies"
    assert states(as_(C)) == {"Ana": None, "Ben": None}


def test_nobody_accepts_their_own_request(as_):
    a = as_(A)
    a.post("/api/buddies", json={"user_id": B})
    assert a.post(f"/api/buddies/{B}/accept").status_code == 404
    assert as_(C).post(f"/api/buddies/{A}/accept").status_code == 404
    assert states(a)["Ben"] == "asked"


def test_asking_someone_who_asked_you_makes_you_buddies(as_):
    as_(A).post("/api/buddies", json={"user_id": B})
    r = as_(B).post("/api/buddies", json={"user_id": A})
    assert r.status_code == 200 and r.get_json()["state"] == "buddies"


def test_a_declined_request_is_quiet_and_asking_again_does_nothing(as_):
    a, b = as_(A), as_(B)
    a.post("/api/buddies", json={"user_id": B})
    assert b.post(f"/api/buddies/{A}/decline").status_code == 200
    assert states(a)["Ben"] == "asked"  # the asker isn't told
    assert states(b)["Ana"] is None
    assert a.post("/api/buddies", json={"user_id": B}).get_json()["state"] == "asked"
    assert states(b)["Ana"] is None  # and isn't asked again
    assert b.get(f"/buddies/{A}").status_code == 404


@pytest.mark.parametrize("who, other", [(A, B), (B, A)])
def test_either_side_ends_it_and_the_dives_are_hidden_at_once(as_, who, other):
    make_buddies(as_)
    assert as_(B).get(f"/buddies/{A}/dives/1").status_code == 200
    assert as_(who).delete(f"/api/buddies/{other}").status_code == 204
    assert as_(B).get(f"/buddies/{A}/dives/1").status_code == 404
    assert as_(B).get(f"/buddies/{A}").status_code == 404
    assert as_(who).delete(f"/api/buddies/{other}").status_code == 404


@pytest.mark.parametrize(
    "body, status",
    [({"user_id": A}, 400), ({"user_id": 999}, 404), ({"user_id": "2"}, 400), ({}, 400)],
)
def test_requests_that_make_no_sense(as_, body, status):
    assert as_(A).post("/api/buddies", json=body).status_code == status


def test_a_disabled_account_disappears(as_, people):
    make_buddies(as_)
    people.execute("UPDATE user SET disabled_at = '2026-01-01' WHERE id = 1")
    people.commit()
    assert states(as_(B)) == {"Cleo": None}
    assert as_(B).get(f"/buddies/{A}/dives/1").status_code == 404
    assert as_(C).post("/api/buddies", json={"user_id": A}).status_code == 404


# --- what a buddy sees --------------------------------------------------------------------


def test_a_buddy_sees_the_shared_dives_and_only_those(as_):
    make_buddies(as_)
    page = text(as_(B).get(f"/buddies/{A}"))
    assert "Night pier" in page and "Salt Pier" in page and "Secret spot" in page
    assert HIDDEN not in page and JOURNAL not in page
    assert as_(B).get(f"/buddies/{A}/dives/2").status_code == 404


def test_a_buddys_dive_sheet_shows_the_dive_and_nothing_personal(as_):
    make_buddies(as_)
    page = text(as_(B).get(f"/buddies/{A}/dives/1"))
    for shown in ("Ana", "Night pier", "Salt Pier", "Bonaire", "No. 41", "18.5", "27.4"):
        assert shown in page, shown
    for kept in (HIDDEN, JOURNAL, "45.6789", "207.125", "/api/dives/", "data-field"):
        assert kept not in page, kept


def test_the_journal_is_shown_only_when_its_owner_says_so(as_):
    make_buddies(as_)
    assert "keeps the journal" in text(as_(B).get(f"/buddies/{A}/dives/1"))
    r = as_(A).patch("/api/dives/1", json={"notes_shared": True})
    assert r.status_code == 200 and r.get_json()["notes_shared"] is True
    page = text(as_(B).get(f"/buddies/{A}/dives/1"))
    assert JOURNAL in page and HIDDEN not in page


def test_the_fields_a_buddy_gets_are_exactly_these(app, as_):
    """Below the page: what access.py hands any page at all (ADR 0065). A new field goes here
    on purpose."""
    from flask import g

    from thermocline.buddies import access

    make_buddies(as_)
    with app.test_request_context():
        g.account = {"id": B}
        dive = access.shared_dive(A, 1)
        samples, conditions = access.samples_and_conditions(A, dive)
    assert set(dive.keys()) == {
        *("id", "dive_number", "title", "start_local", "duration_s", "max_depth_m"),
        *("avg_depth_m", "min_temp_c", "max_temp_c", "rating", "notes_shared", "journal"),
        *("site_id", "site_name", "site_area", "site_country", "site_lat", "site_lon"),
        *("at_private_site", "trip_id", "trip_name"),
    }
    assert dive["trip_id"] is None and dive["trip_name"] is None  # its trip is private
    assert dive["journal"] == ""  # not shared, so not handed over either
    assert set(samples[0]) == {"t_s", "depth_m", "temp_c", "ndl_s", "deco_stop_m"}
    assert "sources_json" not in conditions and "captured_at" not in conditions


def test_a_private_site_stays_private(as_):
    make_buddies(as_)
    page = text(as_(B).get(f"/buddies/{A}/dives/3"))
    assert "Secret spot" in page and "private site" in page.lower()
    assert HIDDEN not in page and "12.3456" not in page and "12.34" not in page


def test_someone_who_is_not_a_buddy_gets_the_answer_of_a_missing_page(as_):
    make_buddies(as_)
    c = as_(C)
    for path in (f"/buddies/{A}", f"/buddies/{A}/dives/1"):
        missing = path.replace(f"/{A}", "/999", 1)
        assert c.get(path).status_code == 404
        assert c.get(path).get_data() == c.get(missing).get_data()


def test_a_buddy_changes_nothing_and_the_owners_routes_stay_the_owners(as_):
    make_buddies(as_)
    b = as_(B)
    assert b.get("/dives/1").status_code == 404
    assert b.get("/api/dives/1").status_code == 404
    assert b.get("/api/dives/1/samples").status_code == 404
    assert b.patch("/api/dives/1", json={"title": "x"}).status_code == 404
    assert b.get("/api/dives").get_json() == []


def test_a_dive_is_reached_only_through_its_own_owner(as_):
    """B is Ana's and Cleo's buddy: Ana's dive under Cleo's address is missing."""
    make_buddies(as_)
    make_buddies(as_, C, B)
    assert as_(B).get(f"/buddies/{C}/dives/1").status_code == 404


# --- the owner decides --------------------------------------------------------------------


def test_taking_a_dive_back_hides_it(as_):
    make_buddies(as_)
    r = as_(A).patch("/api/dives/1", json={"audience": "private"})
    assert r.get_json()["audience"] == "private"
    assert as_(B).get(f"/buddies/{A}/dives/1").status_code == 404


@pytest.mark.parametrize(
    "body", [{"audience": "everyone"}, {"audience": None}, {"notes_shared": "yes"}]
)
def test_sharing_takes_only_the_values_it_knows(as_, body):
    assert as_(A).patch("/api/dives/1", json=body).status_code == 400


def test_several_dives_shared_at_once(as_, people):
    r = as_(A).post(
        "/api/dives/edit-bulk", json={"dive_ids": [1, 2, 3], "changes": {"audience": "private"}}
    )
    assert r.get_json() == {"updated": 3}
    assert {r[0] for r in people.execute("SELECT audience FROM dive")} == {"private"}


def test_all_my_dives_at_once_and_nobody_elses(as_, people):
    people.execute(
        "INSERT INTO dive (id, user_id, fingerprint, start_local) VALUES (9, 2, 'b:1', '2026-06-01')"
    )
    people.commit()
    r = as_(A).post("/api/sharing/all-dives", json={"audience": "buddies"})
    assert r.get_json() == {"updated": 1}  # two were shared already
    got = people.execute("SELECT id, audience FROM dive ORDER BY id").fetchall()
    assert [tuple(r) for r in got] == [
        (1, "buddies"),
        (2, "buddies"),
        (3, "buddies"),
        (9, "private"),
    ]
    assert as_(A).post("/api/sharing/all-dives", json={"audience": "x"}).status_code == 400


NEW = {"start_local": "2026-08-01T10:00", "duration_s": 600, "max_depth_m": 5}


def test_a_new_dive_follows_the_accounts_default(as_):
    a = as_(A)
    assert a.get("/api/sharing").get_json() == {"new_dives": "buddies"}
    assert a.post("/api/dives", json=NEW).get_json()["audience"] == "buddies"
    assert a.put("/api/sharing", json={"new_dives": "private"}).get_json() == {
        "new_dives": "private"
    }
    assert a.post("/api/dives", json=NEW).get_json()["audience"] == "private"
    assert a.put("/api/sharing", json={"new_dives": "all"}).status_code == 400
    assert as_(B).get("/api/sharing").get_json() == {"new_dives": "buddies"}


@needs_libdc
def test_an_imported_dive_follows_the_accounts_default(as_, people):
    as_(B).put("/api/sharing", json={"new_dives": "private"})
    upload(as_(B), ("a.fit", fitfile.dive()))
    upload(as_(C), ("a.fit", fitfile.dive()))
    got = people.execute("SELECT user_id, audience FROM dive WHERE user_id > 1 ORDER BY 1")
    assert [tuple(r) for r in got] == [(B, "private"), (C, "buddies")]


# --- pages --------------------------------------------------------------------------------


def test_the_buddies_page_lists_everyone_by_what_can_be_done(as_):
    as_(B).post("/api/buddies", json={"user_id": A})
    page = text(as_(A).get("/buddies"))
    assert "Ben" in page and 'data-action="accept"' in page
    assert "Cleo" in page and 'data-action="ask"' in page
    assert 'href="/buddies"' in text(as_(A).get("/logbook"))


def test_a_waiting_request_shows_on_the_logbooks_buddies_tab(as_):
    assert "1 request" not in text(as_(A).get("/logbook"))
    as_(B).post("/api/buddies", json={"user_id": A})
    assert "1 request" in text(as_(A).get("/logbook"))


def test_the_owners_sheet_says_who_can_see_it(as_):
    page = text(as_(A).get("/dives/1"))
    assert 'id="dive-audience"' in page and 'id="notes-shared"' in page


def test_names_and_titles_are_escaped(as_, people):
    people.execute("UPDATE user SET name = '<b>x</b>' WHERE id = 1")
    people.execute("UPDATE dive SET title = '</script><b>x', notes_shared = 1 WHERE id = 1")
    people.execute("UPDATE dive SET journal = '</script><b>x' WHERE id = 1")
    people.commit()
    make_buddies(as_)
    for path in ("/buddies", f"/buddies/{A}", f"/buddies/{A}/dives/1"):
        assert "<b>x" not in text(as_(B).get(path)), path


# --- "my data" ----------------------------------------------------------------------------


def test_my_data_names_no_buddy(as_, tmp_path):
    import sqlite3

    make_buddies(as_)
    r = as_(B).get("/data/thermocline.sqlite3")
    assert r.status_code == 200
    path = tmp_path / "mine.sqlite3"
    path.write_bytes(r.data)
    copy = sqlite3.connect(path)
    assert copy.execute("SELECT count(*) FROM buddy").fetchone()[0] == 0
    assert copy.execute("SELECT name FROM user").fetchall() == [("Ben",)]
