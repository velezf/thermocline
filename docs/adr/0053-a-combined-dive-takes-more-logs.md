# 0053: A combined dive takes more logs; the logbook keeps its place

Status: accepted, 2026-12-03. Supersedes ADR 0051's "no edit: to add a log, split and combine
again", its 409 for any dive already in a combination, and its hint "between two consecutive
single dives".

## Decision

- **Combining may include whole combined dives.** `POST /api/combinations`
  (`create_combination` in `src/thermocline/logbook/combinations.py`) accepts dives that are
  already combined when every part of their combination is in the request.
  - The combinations they were in are replaced by one new combination of all the dives. Only
    `combination` and `combination_dive` rows are written, as before. A part's `dive` row never
    is.
  - The rule for one dive (`combine_problem`, `COMBINE_GAP_S`) applies to all the logs
    together. A refused request leaves the old combinations as they were.
  - Still 409 with `reason: "combined"`:
    - a combination only partly included, which would take a log out of it (`combined` names
      the included parts);
    - dives that are exactly one combination already (nothing to combine).
- **The "Combine?" hint sits between any two consecutive rows**, single dives or combinations,
  whose logs together the API would accept (`combine_hints` in `logbook/pages.py`). Its text
  names both rows ("No. 29 + 30 and No. 31 + 32: 8 min apart"); the gap runs from the older
  row's latest end to the newer row's start. One click per surfacing builds up a dive of any
  number of logs. The batch bar's Combine already sent every part of a selected combined row,
  so it needed no change.
- **Three or more logs numbered one after another show as a range**, "29–32"
  (`Combined.numbers`). This applies on the logbook row, the card, the combined view and the
  part's sheet. Pairs keep "41 + 42". A gap in the numbers, or a log without a number, keeps
  the "+" form ("7 + 9 + 10").
- **The logbook keeps its place across its reloads.** These are Combine (the hint and the
  batch bar), Edit details, Add to trip and Add to course.
  - The list scrolls inside `<main>` (`.logbook-page main` in `logbook.css`), and browsers do
    not restore an inner scroller on reload. That is why every reload landed at the top.
  - At the click, `logbook.js` saves the first row in view, its offset and the scroll position
  in `sessionStorage`. For the forms it saves them when the first form opens, because opening
  one scrolls up to it.
  - After the reload, the row holding any of those dives goes back to the same offset
    (`static/js/logbook/place.js`). Finding the row by any of its dives means a row absorbed
    into a combination still counts.
  - Near the end of the list the page may be too short to reach the same offset.

## Alternatives

- **Keep the 409 and "split, then combine again":** this is what Frank hit. "Combine seems
  to be limited to two dives, I've got a few that we came up several times for navigation,
  planning, class discussions etc." The hints pair only single dives, so after the first click
  a dive in four logs could not be finished from the logbook at all.
- **Extend the existing combination in place (keep its id):** this needs a second write path
  for "add" next to "create", and a rule for which id survives when two combined dives join.
  Replacing them is one path. SQLite may reuse the freed id anyway.
- **A looser gap for a deliberate Combine than for the hint** (asked 2026-12-03: hint 10 min,
  Combine 1 h; or one rule at 30 min): Frank chose to keep 10 min. On Lake Allure's AOW day
  (18 May 2024) the class surfacings of 16 and 19 min stay separate dives. Homestead Crater's
  two real dives, 21 min apart, would have been offered under a 30 min rule.
- **Wrapping the No. cell instead of a range:** the table lays out its columns automatically,
  so a long label still widens the column. A range keeps the row on one line.
- **The browser's own scroll restoration:** it covers the window, not `<main>`. Moving the
  page to window scrolling would change every logbook page's layout.

## Evidence

- Frank's log, read only, 2026-12-03: five combinations, all pairs made from the hints the same
  morning. Nos. 29 + 30 and 31 + 32 (Angel City, 20 Jun 2025) are one dive in four logs, 69,
  452 and 225 s apart. Nos. 3 + 4 and No. 5 (Lake Allure) are 4 min apart.
- Tests: `tests/test_logbook_combined_api.py` ("more than two logs"),
  `tests/test_logbook_combined_pages.py` (hints next to combined rows, ranges),
  `tests/js/logbook/place.test.js`.
- Headless Chrome over CDP on a copy of Frank's log (1280 × 800), 2026-12-03:
  - before the change, a plain reload took `<main>` from 1500 px to 0;
  - two hints showed: "No. 29 + 30 and No. 31 + 32: 8 min apart" and "No. 3 + 4 and No. 5:
    4 min apart";
  - the first hint, clicked mid-page, gave one "29–32" row (52 min). The scroll stayed at
    2791 px, No. 38 at −42 px, and the new row landed where "31 + 32" had been (344 px);
  - the batch bar's Combine of "3 + 4" and No. 5 gave "3–5". This was the end of the list, so
    No. 14 came back 23 px lower, at the page's last scroll position;
  - Edit details: No. 53 was at −36 px before the form opened and at −36 px after saving;
  - "29 + 30 + 31 + 32" first widened the No. column from 72 to 144 px and every row from 57
    to 94 px. With the range, widths and heights match the live log;
  - no JavaScript errors.

## Consequences

- A combination's id changes when it takes more logs. Nothing stores combination ids outside
  the two tables, and `/combinations/<id>` links are built from the current id on every page.
- Splitting a dive of several logs splits it back into single logs, not into the earlier
  pairs. Combining again is one hint click per surfacing.
