# 0037: The logbook groups a trip's dives under a header, with its courses inside

Status: accepted, 2026-12-01

## Decision

- The logbook list puts a header row over each run of consecutive dives on one trip, as it does
  for courses (ADR 0030). The header links the trip and shows its name, the whole trip's dates
  (`date_range` in `src/thermocline/logbook/sheet.py`) and its dive count, "1 of 2 dives" when
  other dives interrupt it.
- Trips are the outer group and courses the inner one: within a trip's run, consecutive dives of
  one course get their own header, indented. A course that crosses a trip's edge gets a header on
  each side. Both levels come from `group_runs` in `sheet.py`.
- The batch bar gains **Add to trip**: an existing trip gains the selected dives, or a new one is
  made with them (`tripRequest` in `static/js/logbook/list.js`, `/api/trips`). A dive is on one
  trip (`dive.trip_id`), so adding it to a trip moves it off any other, as the trip page's picker
  already did (ADR 0020). Add to trip and Add to course share one form setup in `logbook.js`, and
  only one batch form is open at a time.
- The text filter matches a dive's trip name, and a trip header shows while any of its dives does.

## Alternatives

- Courses outside trips: a class taken on a dive trip would split the trip into pieces around
  it, and a trip is the longer span.
- A trip column instead of header rows: Frank asked for "the same idea" as courses, and a column
  repeats the name on every row.
- Collapsible trip runs: not asked for, and the filter already narrows the list to one trip.

## Evidence

- Frank, 2026-12-01: "the way classes are handled on the logbook page is great, can we do the
  same idea for trips".
- Tests: `tests/test_logbook_pages.py` (`test_logbook_groups_a_trip_s_dives_under_one_header`,
  `test_logbook_trip_interrupted_by_another_dive_gets_two_headers`,
  `test_logbook_nests_a_course_inside_its_trip`,
  `test_logbook_course_split_by_a_trip_gets_a_header_on_each_side`,
  `test_logbook_offers_add_to_trip`); `group_runs` in `tests/test_logbook_sheet.py`; `tripRequest`
  in `tests/js/logbook/list.test.js`.
- Headless Chrome on a copy of Frank's log (78 dives, 3 trips, 1 course):
  - Bonaire 2025 and Key Largo each showed one header.
  - Add to trip → New trip put the six 18 May 2024 dives on a trip, with the Advanced Open Water
    header indented inside it.
  - Adding the two 15 Apr 2025 dives to Bonaire 2025 kept its 14 (16 stored) and widened its
    dates to "15 Apr – 20 Jun 2025".
  - Filtering "bonaire" showed 16 dives under that one header, "advanced" showed the trip and
    the course headers, and no match hid every header.
  - No JS errors.
