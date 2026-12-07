# 0062: A public front page at `/welcome`; the bare home address leads there when nobody is signed in

Status: accepted, 2026-12-06

## Context

Someone not signed in who opened the site got the sign-in card: one button, and a line
saying accounts are by invitation. A friend holding a link, or someone arriving from the
repository, could not tell what Thermocline is. Frank, 2026-12-06: "can we build a better
public landing page. Something a bit descriptive and showcases what makes it special and
different".

## Decision

- **One page anyone may read:** `GET /welcome`, owned by `thermocline.web` (template
  `web/welcome.html`, stylesheet `static/css/welcome.css`). Its endpoint is `FRONT_PAGE` in
  `PUBLIC_ENDPOINTS` (`src/thermocline/auth/__init__.py`).
- **The bare home address leads there.** A GET of `/` with no query, from someone not
  signed in, is redirected to `/welcome`, where it used to go to `/signin?next=/`.
  - With a query it is a link into the map (`/?site=...`, from the logbook): that still
    goes through sign-in and comes back.
  - Every other page is unchanged.
  - Signed in, `/` is the map as before, and `/welcome` is the same page with "Open your
    map" where "Sign in" is.
- **It is the same for everyone and reads nothing stored.** Every dive, place and number in
  its drawings is an invented example, and the captions say so (ADR 0011).
- **It runs no script and loads nothing from another site:** no tiles, fonts or CDN, so
  opening it tells no third party. The drawings are inline SVG. Movement is CSS, and off for
  anyone who asked for less (`prefers-reduced-motion`).
- **Colours come only from the theme tokens** (`base.css :root`), in the stylesheet and in
  the drawings.
- **It says only what the app has.** The map and its layers, the import, the logbook page,
  trips, courses and tags, combined and hand-entered dives, the conditions kept with a
  dive, the outlook, passkeys by invitation, who can see what, the two exports, the licence.
  It leaves out buddies (ADR 0057, not built) and Garmin (not started).
- **The outlook's fourth level is not quoted.** The page shows three and says the fourth is
  ruder.
- **A page may bring its own top bar** (`{% block header %}` in `templates/base.html`): the
  app's five links would each send a visitor to sign-in.
- **`SOURCE_URL`** (`src/thermocline/web/__init__.py`) is where the address of the code is
  stated.

## Alternatives

- **The page at `/` itself for a signed-out visitor,** chosen inside the map's view: the
  home endpoint would have to be public, so "a private endpoint is never reached signed
  out" would rest on one `if` in one view. The redirect keeps that rule whole, for the price
  of `/welcome` in the address bar.
- **The gate rendering the page in place at `/`:** keeps the address, but one address would
  answer with two pages depending on a cookie, and the gate would call a view by name.
- **The passkey button on the front page:** saves a returning diver one click a month
  (`SESSION_DAYS`), and ties the page to the sign-in script's element ids. A link to
  `/signin` is enough.
- **Screenshots of the real app:** they would show Frank's dives or need a staged database,
  and put binary files in the repository. A drawing in the page's own markup follows the
  theme and cannot leak a dive.
- **A live map on the page:** every visitor's browser would call Esri and unpkg.
- **A depth read-out that follows the scroll:** needs a script, or CSS some browsers lack.
  The depth on each section carries the idea without it.

## Evidence

- `tests/test_front_page.py`, each test failing before the change:
  - who gets the page: public; `/` signed out goes to it; a link into the map and every
    other page still go to sign-in; signed in, `/` is the map;
  - what it says: by invitation, the link to the code, none of the app's navigation, every
    in-page link has its section, a description for search engines and link previews;
  - what it makes a browser do: nothing fetched from another site, no script, no raw colour
    in the stylesheet or the drawings, nothing from the database.
- `tests/test_auth.py` pins the public allowlist with the new endpoint;
  `tests/test_isolation.py` lists the route; `tests/test_app.py` checks its icon links and
  headers.
- Looked at in Chrome at 1440 px, and at a phone's 390 px through the DevTools protocol:
  the document is as wide as the window at both, with nothing to scroll sideways except the
  hero's dive drawing, which scrolls inside its own frame on a phone.
- In the image built from this branch, asked with a proxy header as on the server: `/`
  answered 302 to `/welcome`; `/welcome` 200 with the four headers of ADR 0061; the
  stylesheet was served; `/logbook` still went to `/signin?next=/logbook`.

## Consequences

- **The public surface grew by one page,** which takes no input and reads nothing stored.
- **Its claims are kept true by hand.** When a feature lands or goes (buddies, Garmin),
  this page is part of that change.
- **A returning diver whose session ran out** lands on the front page and signs in with one
  more click. Bookmarks deeper in the app behave as before.
- **A link preview shows the 180 px icon** until someone draws a wider picture.
- **Anyone's copy says the same:** the text speaks of "a Thermocline", never of one server.
- **The sign-in page has no link back to the front page.** It belongs to `thermocline.auth`;
  a next step if wanted.
