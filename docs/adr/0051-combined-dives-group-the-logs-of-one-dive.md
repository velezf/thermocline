# 0051: Combined dives group the logs of one dive; nothing is merged

Status: proposed, 2026-12-02

## Decision

- **A combination is a grouping only.** Two or more logs of one dive show as one row on the
  logbook list. The cases are a dive split by a brief surfacing (the computer ended the dive
  and started a new log) and the same dive on two computers (overlapping times).
  - It lives in `combination` and `combination_dive` (`src/thermocline/schema.sql`), shaped
    like `course` and `course_dive` (ADR 0030): `combination_dive` is keyed by dive, so a
    dive is in at most one combination.
  - The parts' `dive` rows, samples, raw logs and conditions snapshots are never written.
    Splitting deletes only the combination's own rows, so it loses nothing.
  - A combination left with fewer than two parts (a part's dive deleted) is removed by a
    trigger in `schema.sql`, whichever package deleted the dive.
- **The API** is `/api/combinations` in `src/thermocline/logbook/combinations.py` (contract
  in `docs/api.md`): create from `dive_ids`, read, delete (split). There is no edit: to add a
  log, split and combine again.
- **The rule for one dive** (`combine_problem` in `combinations.py`):
  - at least two distinct dives that exist (else 400);
  - none already in a combination (else 409);
  - in start order, each part starts less than `COMBINE_GAP_S` (10 minutes) after the latest
    end of the parts before it. Overlap is allowed, which covers two computers. There is no
    same-day rule: the gap rule already keeps the parts in one span, and a night dive may
    cross midnight;
  - the same site, the same trip and the same course, where "none" is a value: two unplaced
    dives may be combined, an unplaced dive and a placed one may not (409, naming what
    differs).
- **Mixed site, trip or course is refused, not followed.** A combination is one row inside
  one trip run and one course run. Following the first part would show a log under a trip it
  is not on and count it in the wrong place. Fixing that would mean writing the parts' rows,
  which the grouping never does. The 409 says what to put right first. The logbook's batch
  actions then apply to every part of a selected combined row, so the parts stay together.
- **Parts that drift apart later** are not prevented. Another page can still move one part:
  the trip or course page's picker, or Change site on a part's sheet. The combination then
  follows its first part on the list, and its view says which rule the parts no longer meet.
- **The logbook row.** One row per combination, placed at its first part's start. It shows:
  - the numbers of all its parts ("41 + 42"), linking to the combined view;
  - time = the union of the parts' time intervals, right for both split and overlapping
    logs;
  - the deepest depth and the coldest temperature;
  - every part's tags, and the first part's rating that has one;
  - filter text from every part.

  It sits inside trip and course grouping (`group_runs`) as one row.
- **Counted once** everywhere the logbook package counts dives:
  - the logbook's totals (dives; bottom time with the union; deepest);
  - trip and course header counts;
  - `/trips` and `/courses`;
  - `/trips/<id>` and `/courses/<id>` (count, time underwater, and one card per
    combination);
  - `/sites` (site, area and country counts).
  - The Add to trip and Add to course choices count rows on the page.
- **The combined view** (`/combinations/<id>`) shows each session from its computer:
  - vendor, model and serial; start, duration and max depth; its own profile chart;
  - the time at the surface (or the overlap) between sessions;
  - a link to each part's own sheet.

  Each part's sheet says it is part of a combined dive and links back. Split is on the
  combined view, and its Change site opens the picker on every log (`/inbox?dives=`).
- **Combine** from the logbook's selection: a button in the batch bar.
- **Suggestions, never automatic.** The logbook list shows a "Combine?" hint between two
  consecutive single dives exactly when combining that pair would succeed: the same site
  (or both unplaced), trip and course, and less than `COMBINE_GAP_S` apart or overlapping.
  One click asks for confirmation, then combines. The threshold is defined once, in
  `combinations.py`, and the API and the hint share the rule.
- **Conditions stay per part.** Each part keeps its own snapshot. The combined view links to
  the first part's sheet rather than copying the conditions markup.
- **The Subsurface export is unchanged** (`thermocline.export`, ADR 0023): the parts export
  as separate dives, as they are stored. Subsurface's own merge is the diver's choice there.

## Alternatives

- **Merging the logs into one dive** (as Subsurface's "merge dives" does): loses each
  computer's profile and source record. Frank, asking for this stream: "I don't love merging
  dives - need to maintain provenance - maybe on the log they can be combined but with the
  card for that dive it should still show the data for each session from the computer -
  maybe handle this like trips?"
- **A `dive.combination_id` column:** another writer on the `dive` table. A separate table is
  written only by `thermocline.logbook`, as for courses.
- **A looser API rule than the hint** (any gap, or a same-day rule): it would allow combining
  two ordinary dives with a surface interval between them. With one rule the hint never
  offers what the API refuses. If Frank wants a looser rule, it is the one constant.
- **Following the first part when site, trip or course differ:** rejected above. It shows a
  log in a group it is not in, and putting it right would mean writing the parts.
- **Storing a kind ("split" or "two computers"):** the view derives it from the parts'
  computers and overlaps, so there is nothing stored that could contradict them.
- **Automatic combining on import:** Frank asked for suggestions he confirms. An import
  never writes logbook fields (ADR 0005).

## Evidence

- Frank's request (above), then "make moves".
- Frank's log, read only: 78 dives from one computer. Seven consecutive same-site pairs are
  under 10 minutes apart (gaps 69–452 s); every other pair is 16 minutes or more.
- Tests: `tests/test_logbook_combined_api.py`, `tests/test_logbook_combined_pages.py`,
  `tests/js/logbook/combine.test.js`.
- Headless Chrome on a copy of Frank's log (78 dives), 2026-12-02:
  - The list showed those seven "Combine?" hints, 1–8 min apart. Filtering for a site
    elsewhere hid them all.
  - The hint between No. 51 and No. 52 (a 39 s log, then 5 min at the surface) combined them
    after the confirmation: 77 rows, one "51 + 52" row, 43 min.
  - Combine in the batch bar did the same for No. 63 and No. 64: 76 rows. Both sat in their
    trip, whose header went from 21 to 19 dives; 63 + 64 sat in its course ("2 of 3 dives").
  - Combining No. 29 and No. 32 was refused: "No. 32 starts 53 min after the dive before it
    ends; the logs of one dive are less than 10 min apart."
  - The view of 63 + 64 showed two sessions, each with its computer, start, duration, depth
    and its own profile, "6 min at the surface" between them, 42 min in all. No. 63's sheet
    said "Part of a combined dive: No. 63 + 64" and still drew its profile.
  - Split on both views went back to `/logbook` with 78 rows; the copy held 78 dives and no
    combination. No JavaScript errors.

## Consequences

- A part moved on its own by another page leaves the combination in two groups. The view
  says so, and Split or moving the other part puts it right.
- Counts outside the logbook package still count stored dives: the Data page's totals (it
  describes the database file) and the map's `dive_count` (`GET /api/sites.geojson`, owned by
  `thermocline.api`).
- The trip and course pages' membership pickers list each part on its own line, since they
  write membership dive by dive.
