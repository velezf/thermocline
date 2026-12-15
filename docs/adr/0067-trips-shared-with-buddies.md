# 0067: Trips shared with buddies show their shared dives, and nothing of the others

Status: proposed, 2026-12-15

## Decision

- **A trip has an audience, as a dive has** (ADR 0057: "Trips work the same way"): `private` or
  `buddies`, with the journal shared separately. New trips follow the account's one default for dives
  and trips; trips already in a log are open to buddies (migration 8), as Frank decided for dives
  on 2026-12-15 (ADR 0065).
- **Each dive still decides for itself.** Sharing a trip opens none of its private dives, and making
  a trip private hides none of its shared ones; they just stop naming it.
- **A buddy sees the trip through its shared dives:** the dates and the count come from those alone,
  so a private dive doesn't show as a gap.
- **A trip with no shared dive doesn't show at all,** so a trip somebody is still planning, or keeps
  to themselves dive by dive, isn't given away by its name.
- The owner's trip page says how many of its dives are open. "Share all my dives" and "Make all
  private" on `/buddies` change dives only, and a trip follows by the rule above.

## Alternatives

- **Sharing a trip shares its dives:** one click, but it would open a dive its owner had closed.
- **Showing "5 dives, 2 private":** honest, and tells a buddy exactly what was kept from them.

## Evidence

- `tests/test_buddy_trips.py`: the owner, a buddy and someone who isn't, with a trip that is
  open, one that is private, one whose dives all are, and an empty one.

## Consequences

- Courses stay private.
- A trip that two buddies were both on is still two trips, one in each log.
