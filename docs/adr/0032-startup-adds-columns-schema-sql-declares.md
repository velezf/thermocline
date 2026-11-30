# 0032: Startup adds the columns schema.sql declares that an existing database lacks

Status: accepted, 2026-11-30

## Decision

- `init_db` (`src/thermocline/db.py`, run at every startup and by `flask init-db`) first calls
  `add_missing_columns`: it builds `schema.sql` in memory and, for each existing table, adds each
  declared column the database lacks with `ALTER TABLE ... ADD COLUMN` (type, NOT NULL, constant
  default, foreign key). Then `CREATE ... IF NOT EXISTS` adds missing tables and indexes.
  `schema.sql` stays the one authority for the schema.
- It refuses, with the column named, what SQLite cannot add to a table with rows: a key, NOT NULL
  without a default, a non-constant default. CHECK constraints on an added column are not
  carried; such a column needs its own migration.
- First use: `dive.title`, the dive's name on its sheet (editable, `PATCH /api/dives/<id>`), kept
  off the logbook list but matched by its filter.

## Alternatives

- Numbered migration scripts: the right tool once columns are renamed or reshaped; for added
  columns they would restate `schema.sql`.
- New tables only (as `course_dive`, ADR 0030): a side table for a dive's title is awkward.
- Asking users to rebuild the database: loses the logbook.

## Evidence

- Frank, 2026-11-30: "on the log book detial page it would be nice to be able to title the dive.
  I get on the main log page maybe not on that individaul dive page def."
- Tests in `tests/test_app.py`: `test_add_missing_columns_adds_only_what_is_missing`,
  `test_add_missing_columns_refuses_a_column_sqlite_cannot_add`,
  `test_init_db_adds_a_column_schema_sql_declares_to_an_existing_database`,
  `test_init_db_adds_course_tables_to_an_existing_database`. A copy of Frank's log (78 dives)
  gained `dive.title` and the course tables at startup, every dive intact with an empty title.

## Consequences

- An added column sits at the end of the table in older logs and in its declared place in new
  ones; the code reads columns by name.
- Columns are never removed or changed by startup; doing that needs an explicit migration.
