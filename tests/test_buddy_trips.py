"""Trips shared with buddies (ADR 0067): A's trips as B (a buddy) and C (not one) see them."""

from __future__ import annotations

import pytest

A, B, C = 1, 2, 3
JOURNAL, HIDDEN = "JOURNAL-19be", "HIDDEN-c04d"
OPEN, CLOSED, SECRET_DIVES, EMPTY = 1, 2, 3, 4


@pytest.fixture
def trips(app, conn):
    conn.executescript(
        f"""
        UPDATE user SET name = 'Ana' WHERE id = 1;
        INSERT INTO user (id, name) VALUES (2, 'Ben'), (3, 'Cleo');
        INSERT INTO buddy (user_a, user_b, requested_by, status) VALUES (1, 2, 1, 'accepted');
        INSERT INTO site (id, name, lat, lon, created_by) VALUES (1, 'Salt Pier', 12.08, -68.28, 1);
        INSERT INTO site (id, name, lat, lon, created_by, visibility)
            VALUES (2, '{HIDDEN} hideout', 12.3, -68.4, 1, 'private');
        INSERT INTO trip (id, user_id, name, journal, audience) VALUES
            (1, 1, 'Bonaire 2026', '{JOURNAL}', 'buddies'),
            (2, 1, '{HIDDEN} closed', '', 'private'),
            (3, 1, '{HIDDEN} all its dives are private', '', 'buddies'),
            (4, 1, '{HIDDEN} no dives yet', '', 'buddies'),
            (5, 2, 'Ben''s trip', '', 'buddies');
        INSERT INTO dive (id, user_id, fingerprint, start_local, duration_s, max_depth_m, site_id,
                          trip_id, audience, title, dive_number) VALUES
            (1, 1, 'a:1', '2026-06-03T10:00:00', 1800, 18, 1, 1, 'buddies', 'First', 1),
            (2, 1, 'a:2', '2026-06-04T10:00:00', 1800, 18, 2, 1, 'buddies', 'Second', 2),
            (3, 1, 'a:3', '2026-06-29T10:00:00', 1800, 18, 1, 1, 'private', '{HIDDEN} dive', 3),
            (4, 1, 'a:4', '2026-07-01T10:00:00', 1800, 18, 1, 2, 'buddies', 'Fourth', 4),
            (5, 1, 'a:5', '2026-08-01T10:00:00', 1800, 18, 1, 3, 'private', '{HIDDEN} x', 5),
            (6, 2, 'b:1', '2026-06-03T10:00:00', 1800, 18, 1, 5, 'buddies', 'Bens', 1);
        """
    )
    conn.commit()
    return conn


@pytest.fixture
def as_(app, trips):
    class Client:
        def __init__(self, who):
            self.who, self.client = who, app.test_client()

        def __getattr__(self, method):
            def call(*args, **kw):
                app.config["LOCAL_ACCOUNT"] = self.who
                return getattr(self.client, method)(*args, **kw)

            return call

    return Client


def text(resp) -> str:
    return resp.get_data(as_text=True)


def test_a_buddys_page_lists_the_trips_that_show(as_):
    page = text(as_(B).get(f"/buddies/{A}"))
    assert "Bonaire 2026" in page and f'href="/buddies/{A}/trips/{OPEN}"' in page
    assert HIDDEN not in page and JOURNAL not in page


def test_a_trip_shows_its_shared_dives_and_nothing_of_the_others(as_):
    page = text(as_(B).get(f"/buddies/{A}/trips/{OPEN}"))
    assert "Bonaire 2026" in page and "First" in page and "Second" in page
    assert "2 dives" in page and "3 dives" not in page
    assert "29 Jun" not in page  # the private dive would stretch the dates
    assert HIDDEN not in page and "keeps the journal" in page and JOURNAL not in page


@pytest.mark.parametrize("trip", [CLOSED, SECRET_DIVES, EMPTY, 5, 999])
def test_any_other_trip_is_missing(as_, trip):
    r = as_(B).get(f"/buddies/{A}/trips/{trip}")
    assert r.status_code == 404
    assert r.get_data() == as_(B).get(f"/buddies/{A}/trips/12345").get_data()


def test_someone_who_is_not_a_buddy_sees_no_trip(as_):
    assert as_(C).get(f"/buddies/{A}/trips/{OPEN}").status_code == 404
    assert as_(B).get(f"/trips/{OPEN}").status_code == 404
    assert as_(B).get(f"/api/trips/{OPEN}").status_code == 404
    as_(A).delete(f"/api/buddies/{B}")
    assert as_(B).get(f"/buddies/{A}/trips/{OPEN}").status_code == 404


def test_a_dive_names_its_trip_only_when_the_trip_is_shared(as_):
    page = text(as_(B).get(f"/buddies/{A}/dives/1"))
    assert "Bonaire 2026" in page and f'href="/buddies/{A}/trips/{OPEN}"' in page
    page = text(as_(B).get(f"/buddies/{A}/dives/4"))
    assert "Fourth" in page and HIDDEN not in page and "/trips/2" not in page


def test_the_journal_is_shown_only_when_its_owner_says_so(as_):
    r = as_(A).patch(f"/api/trips/{OPEN}", json={"notes_shared": True})
    assert r.status_code == 200 and r.get_json()["notes_shared"] is True
    page = text(as_(B).get(f"/buddies/{A}/trips/{OPEN}"))
    assert JOURNAL in page and HIDDEN not in page


def test_taking_a_trip_back_hides_it_and_leaves_its_dives(as_):
    r = as_(A).patch(f"/api/trips/{OPEN}", json={"audience": "private"})
    assert r.get_json()["audience"] == "private"
    assert as_(B).get(f"/buddies/{A}/trips/{OPEN}").status_code == 404
    assert as_(B).get(f"/buddies/{A}/dives/1").status_code == 200


def test_sharing_a_trip_shares_none_of_its_private_dives(as_, trips):
    as_(A).patch(f"/api/trips/{SECRET_DIVES}", json={"audience": "buddies"})
    assert trips.execute("SELECT audience FROM dive WHERE id = 5").fetchone()[0] == "private"
    assert as_(B).get(f"/buddies/{A}/dives/5").status_code == 404


@pytest.mark.parametrize(
    "body", [{"audience": "all"}, {"audience": None}, {"notes_shared": 1}, {"notes_shared": "yes"}]
)
def test_only_the_values_it_knows(as_, body):
    assert as_(A).patch(f"/api/trips/{OPEN}", json=body).status_code == 400


def test_a_new_trip_follows_the_accounts_default(as_):
    made = as_(A).post("/api/trips", json={"name": "Next"}).get_json()
    assert (made["audience"], made["notes_shared"]) == ("buddies", False)
    as_(A).put("/api/sharing", json={"new_dives": "private"})
    assert as_(A).post("/api/trips", json={"name": "Later"}).get_json()["audience"] == "private"
    own = as_(A).post("/api/trips", json={"name": "Mine", "audience": "buddies"}).get_json()
    assert own["audience"] == "buddies"


def test_the_owners_trip_page_says_who_sees_it(as_):
    page = text(as_(A).get(f"/trips/{OPEN}"))
    assert 'id="trip-audience"' in page and 'id="notes-shared"' in page
    assert "2 of its 3 dives" in page


def test_names_are_escaped(as_, trips):
    trips.execute(
        "UPDATE trip SET name = '<b>x', journal = '</script><b>x', notes_shared = 1 WHERE id = 1"
    )
    trips.commit()
    for path in (f"/buddies/{A}", f"/buddies/{A}/trips/{OPEN}", f"/buddies/{A}/dives/1"):
        assert "<b>x" not in text(as_(B).get(path)), path


def test_a_journal_that_is_not_shared_is_not_handed_to_the_page_either(app, trips):
    from flask import g

    from thermocline.buddies import access

    with app.test_request_context():
        g.account = {"id": B}
        trip, _ = access.shared_trip(A, OPEN)
    assert trip["journal"] == "" and not trip["notes_shared"]
