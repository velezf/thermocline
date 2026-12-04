"""Which sites the signed-in account sees and may change (ADR 0055), decided here only.

- **Visible:** shared sites, and the account's own private ones. Anything else answers as a
  missing site.
- **Editable** (name, position, kind, area, country, POI link): the account's own sites, and
  shared sites for an admin.
- **Visibility** is changed by the site's creator only.
- **Wishlist and notes** are the account's own ``site_note``; any visible site takes one.
- **My sites:** the ones the account created, dived, or keeps a note on.

The ``Site`` shape (docs/api.md) never carries ``created_by``: who added a shared site isn't
shown. It carries ``mine`` (the account added it) and ``editable`` instead.
"""

from __future__ import annotations

from ..auth import current_account, current_owner
from ..db import get_db
from .blueprint import ApiError

# The site's own columns (written by the routes), and the note's.
PLACE_FIELDS = frozenset({"name", "lat", "lon", "kind", "poi_id", "source", "area", "country"})
NOTE_FIELDS = frozenset({"wishlist", "notes"})

_COLUMNS = (
    "site.id, site.name, site.lat, site.lon, site.kind, site.source, site.poi_id, "
    "site.visibility, site.created_at, site.area, site.country"
)
# Parameters, in order: the owner three times (mine, the note, visible), then the caller's.
_SELECT = (
    f"SELECT {_COLUMNS}, COALESCE(note.wishlist, 0) AS wishlist, COALESCE(note.notes, '') AS notes, "
    "site.created_by IS ? AS mine "
    "FROM site LEFT JOIN site_note note ON note.site_id = site.id AND note.user_id = ? "
    "WHERE (site.visibility = 'shared' OR site.created_by = ?)"
)
# "Created, dived or noted by the owner"; three owner parameters.
MY_SITE_SQL = (
    "(site.created_by = ? "
    "OR EXISTS (SELECT 1 FROM dive WHERE dive.site_id = site.id AND dive.user_id = ?) "
    "OR EXISTS (SELECT 1 FROM site_note n WHERE n.site_id = site.id AND n.user_id = ?))"
)


def _is_admin() -> bool:
    account = current_account()
    return bool(account and account["is_admin"])


def _site(row) -> dict:
    site = dict(row)
    site["mine"] = bool(site["mine"])
    site["editable"] = site["mine"] or (site["visibility"] == "shared" and _is_admin())
    return site


def site_rows(where: str = "", params: tuple = (), order: str = "site.id") -> list[dict]:
    """Visible ``Site`` rows, with the account's own wishlist and notes, ``where`` narrowing them."""
    owner = current_owner()
    sql = _SELECT + (f" AND {where}" if where else "") + f" ORDER BY {order}"
    return [_site(r) for r in get_db().execute(sql, (owner, owner, owner, *params))]


def my_site_rows(order: str = "site.id") -> list[dict]:
    """The account's sites: created, dived or noted (``/sites``, the map, exports)."""
    owner = current_owner()
    return site_rows(MY_SITE_SQL, (owner, owner, owner), order)


def visible_site(site_id: int) -> dict | None:
    rows = site_rows("site.id = ?", (site_id,))
    return rows[0] if rows else None


def visible_site_or_404(site_id: int) -> dict:
    site = visible_site(site_id)
    if site is None:
        raise ApiError("site not found", 404)
    return site


def require_editable(site: dict) -> None:
    if not site["editable"]:
        raise ApiError(
            "only the person who added this shared site, or an admin, can change its name, "
            "place or kind; your wishlist and notes are yours to change",
            403,
        )


def save_note(site_id: int, changes: dict) -> None:
    """Merge ``changes`` (wishlist, notes) into the account's note; an empty note is removed."""
    owner, db = current_owner(), get_db()
    row = db.execute(
        "SELECT wishlist, notes FROM site_note WHERE user_id = ? AND site_id = ?", (owner, site_id)
    ).fetchone()
    note = {"wishlist": 0, "notes": "", **(dict(row) if row else {}), **changes}
    if not note["wishlist"] and not note["notes"]:
        db.execute("DELETE FROM site_note WHERE user_id = ? AND site_id = ?", (owner, site_id))
        return
    db.execute(
        "INSERT INTO site_note (user_id, site_id, wishlist, notes) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (user_id, site_id) DO UPDATE SET wishlist = excluded.wishlist, "
        "notes = excluded.notes",
        (owner, site_id, int(note["wishlist"]), note["notes"]),
    )


def editable_sql() -> tuple[str, tuple]:
    """A WHERE fragment for the sites the account may change, and its parameters."""
    if _is_admin():
        return "(site.created_by = ? OR site.visibility = 'shared')", (current_owner(),)
    return "site.created_by = ?", (current_owner(),)
