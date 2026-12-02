"""Pages for dives entered by hand (ADR 0052): /dives/new, the logbook's "Add dive" button,
and a manual dive's sheet. Contract: docs/api.md, "Logbook, journal, trips, courses, sites"."""

import re

from thermocline.libdc import DIVEMODES

MINIMAL = {"start_local": "2019-07-04T09:15", "duration_s": 2700, "max_depth_m": 18.3}
CORE_INPUTS = (
    "date",
    "time",
    "dive_number",
    "duration_min",
    "max_depth",
    "avg_depth",
    "min_temp",
    "max_temp",
    "dive_mode",
    "o2",
    "he",
)


def page(client, url, status=200):
    r = client.get(url)
    assert r.status_code == status, url
    return r.get_data(as_text=True)


def create(client, **fields):
    r = client.post("/api/dives", json={**MINIMAL, **fields})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def form_html(body, form_id):
    m = re.search(rf'<form[^>]*id="{form_id}".*?</form>', body, re.DOTALL)
    assert m, f"no #{form_id} form"
    return m.group(0)


def named(html, name):
    return re.search(rf'<(input|select|textarea)[^>]*name="{name}"', html) is not None


# --- /dives/new ------------------------------------------------------------------------


def test_new_dive_page_has_the_form(client, make_site):
    make_site(name="Blue Heron Bridge", area="Riviera Beach", country="United States")
    make_site(
        name="Salt Pier", lat=12.08, lon=-68.28, area="Bonaire", country="Caribbean Netherlands"
    )
    body = page(client, "/dives/new")
    form = form_html(body, "new-dive-form")
    for name in (
        *CORE_INPUTS,
        "site_id",
        "title",
        "buddy",
        "divemaster",
        "tank",
        "start_pressure",
        "end_pressure",
        "weight",
        "suit",
        "entry",
        "visibility",
        "rating",
        "tags",
        "journal",
    ):
        assert named(form, name), name
    assert ">Blue Heron Bridge<" in form and ">Salt Pier<" in form
    assert re.search(r'<option value=""[^>]*>[^<]*Inbox', form)  # no site: placed later
    for mode in DIVEMODES.values():
        assert f'<option value="{mode}"' in form
    assert "js/logbook/diveform.js" in body
    assert 'href="/logbook"' in body


def test_new_dive_page_without_any_site(client):
    form = form_html(page(client, "/dives/new"), "new-dive-form")
    select = re.search(r'<select[^>]*name="site_id".*?</select>', form, re.DOTALL).group(0)
    assert select.count("<option") == 1


def test_logbook_header_offers_add_dive(client, make_dive):
    assert 'href="/dives/new"' in page(client, "/logbook")  # an empty logbook too
    make_dive()
    assert 'href="/dives/new"' in page(client, "/logbook")


# --- a manual dive's sheet -------------------------------------------------------------


def test_a_manual_dive_sheet_says_entered_by_hand(client):
    dive = create(client)
    body = page(client, f"/dives/{dive['id']}")
    assert "Entered by hand" in body
    form = form_html(body, "dive-edit-form")
    for name in CORE_INPUTS:
        assert named(form, name), name
    assert 'data-action="delete-dive"' in body
    assert "js/logbook/diveform.js" in body


def test_a_computer_dive_sheet_keeps_its_computer(client, make_dive):
    d = make_dive(computer_vendor="Shearwater", computer_model="Peregrine")
    body = page(client, f"/dives/{d}")
    assert "Shearwater Peregrine" in body
    assert "Entered by hand" not in body
    assert 'id="dive-edit-form"' not in body
    assert 'data-action="delete-dive"' not in body
    assert "js/logbook/diveform.js" not in body


def test_a_manual_dive_without_a_number_sits_at_its_date(client, make_dive):
    older = make_dive(dive_number=10, start_local="2019-07-01T09:00:00")
    newer = make_dive(dive_number=11, start_local="2019-07-08T09:00:00")
    manual = create(client)["id"]  # 2019-07-04, no number
    body = page(client, "/logbook")
    order = [int(i) for i in re.findall(r'<tr[^>]*data-id="(\d+)"', body)]
    assert order == [newer, manual, older]
    row = re.search(rf'<tr[^>]*data-id="{manual}".*?</tr>', body, re.DOTALL).group(0)
    assert f'<a href="/dives/{manual}">—</a>' in row
    assert "No. —" in page(client, f"/dives/{manual}")
