# 0065: Buddies, first part: asking, sharing a dive, and what a buddy gets

Status: proposed, 2026-12-15

## Context

ADR 0057 decided what buddies are. This records what building its first part settled. Dives
done together, trips' visibility and photos are not in it.

## Decision

- **Every dive is open to buddies by default,** for everyone: new ones (ADR 0057) and those
  already in a log (migration 6). Frank, 2026-12-15: "share all my dives, that should be the
  default for everyone". It shows nobody anything until its owner has accepted a buddy, and the
  journal stays private unless shared. An account changes its default, shares all its dives or takes
  them all back on `/buddies`; one dive on its sheet; several in the logbook's Edit details.
  The database's own default is `private`, so a path that forgets to say shares nothing.
- **The column is `dive.audience`,** not `visibility`: a dive already has `visibility_m`, how far
  you could see.
- **Accounts see each other's names.** `/buddies` lists everyone with an enabled account, since
  that is how you find whom to ask. The invitation page says so.
- **A declined request is quiet.** The asker still sees "asked", and asking again doesn't ask the
  other again. If the one who declined asks later, both have said yes and they are buddies. An
  asker who takes a request back can ask anew.
- **A buddy's dives have their own addresses,** `/buddies/<id>` and `/buddies/<id>/dives/<id>`.
  Every other route still answers only for your own rows, and the isolation tests hold as they
  were. Anyone who isn't a buddy gets the 404 of a page that doesn't exist.
- **One module decides,** `buddies/access.py`: each query checks the connection and the audience
  itself, and names its fields. A column added to `dive` later is not shared until it is added
  there. Left out: gear, tags, gas, tank pressure, buddy and divemaster names, the computer and
  its serial, the GPS fix, the trip, and where the conditions came from (its sources).
- **A private site stays private** (ADR 0055): the buddy reads "A private site", with no name or
  position.
- **"My data" holds no connections:** they name other people.
- **Buddies is a logbook tab,** with a mark when someone waits for an answer. The top bar keeps
  its five links (ADR 0034).

## Alternatives

- **Keeping existing dives private until their owner shares them** (this ADR's first draft): more
  cautious, but then nothing shows when friends first connect. Frank chose sharing.
- **Finding people by e-mail address:** accounts have none; an invitation's address is only a label.
- **Letting `/dives/<id>` answer for a buddy's dive:** one address per dive, but the owner's page
  carries everything, and each addition to it would have to remember who is reading.
- **Telling the asker of a refusal:** honest, and awkward among friends.

## Evidence

- `tests/test_buddies.py`: three accounts (the owner, a buddy, someone who isn't). Each hidden
  field carries a marker that must not appear.
- Twelve rules were broken one at a time. Ten failed a test at once. Two (the journal and an extra
  field handed to the page) showed nothing, because the page withholds them too; they now have a
  test of their own.

## Consequences

- **Accepting a buddy opens the whole log to them,** except dives made private and every journal.
  `/buddies` says how many dives that is.
- A combined dive (ADR 0051) shows a buddy each of its logs as its own dive.
- Trips stay private, and a buddy isn't told a dive was on one.
- Next: dives done together, as ADR 0057 describes.
