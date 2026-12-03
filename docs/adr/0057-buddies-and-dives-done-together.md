# 0057: Buddies see each other's dives, and a dive done together shows who was there

Status: accepted, 2026-12-03

## Context

Frank, 2026-12-03: "the idea if for individuals to "share" a dive like a ride gets shared
in strava as in you can see it was completed together thats the goal."

On Strava, a ride recorded by several people shows each of them on it. Divers already do
something like this on paper: buddies sign each other's logbooks. Once friends share one
database (ADR 0055), two people's records of the same dive can be linked.

## Decision

- **Buddies are mutual.** One person sends a buddy request, and the other accepts or
  declines it. Either side can end the connection at any time.
  - Stored as `buddy (user_a, user_b, status, requested_by, created_at)`, with
    `user_a < user_b`, so a pair has one row.
  - Only accounts on this thermocline can be buddies. Every account is invited
    (ADR 0056), so there are no strangers.
- **Each dive has a visibility:** `private` (only its owner) or `buddies`.
  - It is set per dive. Each account has a default, and a new account's default is
    `buddies`.
  - Trips work the same way.
  - A third level, everyone signed in, waits until strangers can join (ADR 0025's trigger).
- **What a buddy sees** of a visible dive is its sheet, read-only:
  - site, date and time, depth, duration, profile;
  - conditions, rating, title and number.

  The journal and photos stay private unless the owner turns on "show my notes to buddies"
  for that dive.
- **Dives done together.**
  - **Suggestion.** When a dive is saved or imported, the app looks for buddies' visible
    dives that started within 20 minutes of it and overlap it in time. They must be at the
    same site, or within 300 m when the two divers used different site records. Each match
    is offered to both divers: "Dived with Alex?"
  - **Confirmation.** Each diver confirms their own dive into the group, the way a buddy
    signs a paper logbook.
    - A group shows once it has two confirmed dives.
    - Declining hides that suggestion for good.
  - **Tables.**
    - `dive_group (id, created_at)`.
    - `dive_group_member (group_id, user_id, dive_id, status)`, where status is
      suggested, confirmed or declined.
    - `(user_id, dive_id)` is a composite foreign key to the member's own dive
      (ADR 0055), so nobody can add someone else's dive.
    - `dive_id` is unique, so a dive is in at most one group.
  - **Display.**
    - The logbook row and the dive sheet say "with Alex, Sam".
    - The sheet can overlay the group's depth profiles on one chart.
  - **Leaving.** Either diver can take their own dive out of a group at any time. Making a
    dive private hides its details from the group; the group keeps the diver's name.
  - **Combined dives** (ADRs 0051, 0053) are one person's several logs of one dive. A
    combined dive joins a group through its first log, and the group shows the whole
    combined dive.
  - **The free-text `buddy` field stays,** for buddies who aren't on thermocline.
- **Time.** Dive start times are the computer's wall clock, with no time zone (ADR 0004).
  - Two computers at the same site keep the same local time, give or take their clock
    error. So matching compares local times, within the 20 minutes above.
  - Garmin files carry UTC. The Garmin import converts each dive to the site's local time
    when it stores it; that is decided in the import's own ADR.
- **Later, each in its own ADR:**
  - kudos and comments;
  - a feed;
  - "friends who dived here" on a site page;
  - share links (ADR 0025, decision 3).

## Alternatives

- **Automatic grouping with no confirmation** (Strava's way): fewer clicks, but a wrong match
  would put your dive beside someone else's without asking. Confirming is the buddy
  signature divers already know.
- **One-way follows** (Strava's model): suits public profiles and strangers. For invited
  friends who dive together, a mutual buddy is closer to the real relationship.
- **Matching only on the same site record:** misses friends who logged different records for
  the same dive, for example the shore entry and the reef's name.
- **`private` as the default visibility:** safest, but nothing would be shared unless every
  friend changed a setting. The audience is invited friends, and the default is
  `buddies`, not public.

## Evidence

- **Frank, 2026-12-03,** quoted in Context.
- **Data model:** this rests on ADR 0055's shared sites and per-person owners, proposed the
  same day.

## Consequences

- **It is built after the hosting go-live.** It needs ADR 0055's shared sites and owners,
  and friends' dives in the app.
- **The isolation tests (ADR 0055) gain a third account:**
  - B, a buddy of A, sees A's buddy-visible dives and nothing else;
  - C, who isn't a buddy, sees none of A's dives.
- **Ending a buddy connection hides each other's dives at once.** A group keeps the fact
  that they dived together, showing only the name.
- **The match thresholds (20 minutes, 300 m) are first guesses.** They are tuned on the
  first real pairs of dives, as the outlook's thresholds are (ADR 0050).
