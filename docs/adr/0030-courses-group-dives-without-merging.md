# 0030: Courses group a class's dives without merging them; a course is separate from trips

Status: accepted, 2026-11-30

## Decision

- A course (`course` table in `src/thermocline/schema.sql`: name, agency, instructor, Markdown
  notes) groups training dives, such as a PADI Advanced Open Water class. Each dive keeps its own
  record, profile and fingerprint; nothing is merged.
- Membership lives in `course_dive`, keyed by dive, so a dive is in at most one course. It is
  independent of `dive.trip_id`: a course can sit inside a trip.
- `/api/courses` (`src/thermocline/logbook/courses.py`, contract in `docs/api.md`) follows the
  trips API (ADR 0020): writing `dive_ids` replaces the membership and moves those dives out of
  any other course; unknown ids reject the whole request; delete keeps the dives. The trips and
  courses APIs share their validation (`json_object`, `clean_dive_ids` in `trips.py`).
- The logbook list puts a header row over each run of consecutive dives of one course, and its
  batch bar adds the selected dives to an existing course or a new one. Course names are free
  text with PADI's courses offered (`COURSES` in `static/js/logbook/padi.js`, ADR 0031).

## Alternatives

- Merging a class's dives into one, as Subsurface does: loses each dive's profile and source
  record; Frank, 2026-11-30: "I dont love provonance where they get merged but i like the idea
  of grouping".
- A trip with a "course" flag: a dive has one trip, so a class on a dive trip could not be both.
- A `dive.course_id` column: a second writer on the `dive` table (`dive.trip_id` already has two,
  RESUME follow-ups); `course_dive` is written only by `thermocline.logbook`.
- Many courses per dive (an Advanced Open Water deep dive also credits the Deep Diver
  specialty): rare, and it would put one dive under two headers; the credit fits in the notes.

## Evidence

- Tests: `tests/test_logbook_courses_api.py`; the pages in `tests/test_logbook_pages.py`
  (`test_course_page`, `test_logbook_groups_a_course_s_dives_under_one_header`,
  `test_logbook_course_interrupted_by_another_dive_gets_two_headers`,
  `test_course_is_linked_from_the_sheet`); `courseRequest` in `tests/js/logbook/tags.test.js`.
- Headless Chrome on a copy of Frank's log: shift-click selected the six 18 May 2024 dives, Add
  to course made "Advanced Open Water Diver" (PADI) with all six under one "6 dives" header;
  filtering for "advanced" showed those six; the course page listed six cards.

## Consequences

- Courses are not in the Subsurface export (no matching field, ADR 0023); backups carry them.
- A dive moved into a course leaves its previous course without notice; the course page's
  picker shows "in <course>" beside dives that belong to another course.
