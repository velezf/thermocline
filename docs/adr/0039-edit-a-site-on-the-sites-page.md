# 0039: Edit a site from the sites page, one site at a time

Status: accepted, 2026-12-01

## Decision

- The selection bar on `/sites` gains **Edit**, next to Set area. With exactly one site
  selected it opens a form below the bar for that site's name, kind, area, country, notes and
  wishlist mark. **Save** sends only the changed fields to `PATCH /api/sites/<id>` and reloads
  the page. With no site or several selected, Edit is disabled, and its title says to select
  one. The form closes once its site is no longer the only one selected.
- The checks are the map's: `siteEditRequest` in `static/js/logbook/areas.js` calls `siteChanges`
  (`static/js/map/siteedit.js`), and the kinds come from `SITE_KINDS` (`static/js/map/format.js`).
  A known area (any case) keeps its spelling and brings its country unless the country was
  changed by hand, as Set area does (ADR 0033).
- The position doesn't change here. Moving a site needs the map, and the form links to the site
  on the map. Deleting a site also stays on the map, where its question says which dives go back
  to the inbox.
- The page carries each site's editable fields as `site-data` JSON
  (`sites_page` in `src/thermocline/logbook/pages.py`).

## Alternatives

- An Edit button that opens the map's editor (`/?site=`): it leaves the sites page, and Frank
  asked for the button on the selection bar.
- Editing several sites at once (one kind for all, say): Set area already covers the
  several-sites case for areas, and a form with blanks meaning "keep" (ADR 0029) is more than
  was asked for.
- Moving the pin by typed coordinates: the map is the place to see where a site is.

## Evidence

- Frank, 2026-12-01: "it also needs to be easier to edit sites. On the Logbook -> SItes -> then
  when you check a site and you get the pop up to set set area or clear, there should be an edit
  button there."
- Tests: `tests/test_logbook_pages.py::test_sites_page_offers_edit_for_a_selected_site`;
  `siteToEdit` and `siteEditRequest` in `tests/js/logbook/areas.test.js`.
- Headless Chrome on a copy of Frank's log (17 sites):
  - Edit was enabled with one site selected ("Edit Blue Grotto") and disabled with two.
  - The form opened filled in, with all seven kinds offered.
  - A blank name gave "Give the site a name".
  - Renaming Blue Grotto, adding notes and the wishlist mark stored those three and left its
    position unchanged.
  - Typing "key largo" as Invisibles' area stored "Key Largo" with "United States".
  - Selecting a second site closed the form.
  - No JS errors.
