# 0066: Dives done together: matches are worked out on demand, and two people agree on each

Status: proposed, 2026-12-15

## Context

ADR 0057 decided that buddies' dives can be linked when both say so, with a stored suggestion per
dive and shared groups (`dive_group`, `dive_group_member`). Building it changed both.

## Decision

- **A match** is as ADR 0057 says: started within 20 minutes, overlapping in time, at the same site
  or sites within 300 m (`SAME_START_S`, `SAME_PLACE_M` in `buddies/together.py`). Both dives must
  be open to buddies, and both sites shared: a match with a private site would tell the other
  diver where it is.
- **Matches are worked out when someone looks, never stored.** Placing a dive, accepting a buddy,
  combining logs or making a dive private counts at once.
- **What is stored is each person's answer about a pair of dives** (`dived_with`, migration 7), not a
  group. Both said yes: "with Ben". One did: the other is asked "Ben says you dived together".
  This replaces ADR 0057's group tables.
- **No is for good, and quiet,** as a declined buddy request is (ADR 0065): whoever said yes goes on
  seeing "waiting". Either can take their dive out later; that is also a no.
- **Only a dive on offer can be answered.** Any other id gets the 404 of one that doesn't exist.
- **Where it shows:** under the site in the logbook (and in its filter), at the head of the dive's
  sheet and of a combined dive's view, and as a list of open questions on `/buddies`. The sheet
  draws each buddy's depth line over yours.
- **When the other's dive is no longer shown** (made private, or the connection ended), the name
  stays, with no link and no line, as ADR 0057 says. Questions still open go away.
- **A combined dive is one dive** (ADR 0051): an answer about any of its logs counts for all.

## Alternatives

- **ADR 0057's groups:** one yes joins everybody's dive at once, and one table names them all. But
  Ana dives with Ben and with Cleo, who aren't buddies, and the group would show them to each
  other; and joining two half-made groups needs rules of its own. In pairs each person agrees to
  exactly what is shown. Four divers answer up to three questions each.
- **Storing suggestions at import** (ADR 0057): most dives have no site then, so most matches would
  be missed, or need finding again after every change.

## Evidence

- `tests/test_together.py`: four accounts; each rule of the match on its own, the private cases, ids
  that aren't on offer, and combined dives. Fifteen checks were removed one at a time; every one
  the tests rely on was caught, after two tests were added for checks that a second one had hidden.
- Clicked through in Chrome with invented dives of three divers: yes, and "Not together".
- Matching 500 dives against three buddies with 500 each took 0.008 s on the Mac.

## Consequences

- **The depth lines are lined up by the two computers' own clocks.** Clocks a few minutes apart
  shift the lines by as much.
- **The thresholds are still first guesses,** to be tuned on real pairs (ADR 0057).
- A dive with no site is never matched; its GPS fix isn't used, for the same reason as private sites.
- The free-text Buddy field stays, for people who aren't here.
