# 0003: Feature packages plug in through `FEATURES` and `init_app(app)`, one owner per route

Status: accepted, 2026-11-29

## Decision

The app factory knows features only by the module names in `FEATURES`
(`src/thermocline/__init__.py`). For each name whose package and module exist it imports
the module and calls `init_app(app)`; a missing package is skipped, so the app runs with
whatever features are present. Each package registers its own blueprint(s) and CLI
commands there and keeps every file it needs inside its own package (templates under
`templates/<pkg>/`, static under `static/js/<pkg>/`, tests in `tests/test_<pkg>_*.py`).

Every HTTP route and CLI command has exactly one owner package, recorded in the
**Owner** column of `docs/api.md`; other packages call it but never define it. The few
cross-cutting files (`schema.sql`, `__init__.py`, `db.py`, `tests/conftest.py`,
`docs/api.md`, `base.html`, `base.css`, `units.js`) are changed only by the integrator.

ADR 0002 names the mechanism in one line; this ADR records why and what it implies.

## Alternatives

- A central `register_blueprints()` listing every blueprint: each new feature edits the
  same function, so parallel branches conflict on it.
- Entry-point plugins (`pyproject.toml` entry points): needs a reinstall to pick up a
  feature, and `pyproject.toml` would become another shared file.
- One `routes.py` for the whole app: simplest at first, but no ownership boundary.

## Evidence

- The factory's docstring and loop in `src/thermocline/__init__.py` (skips a package that
  `importlib.util.find_spec` cannot find; `test_features_are_all_namespaced` in
  `tests/test_app.py`).
- The first four streams (api, ais, shearwater-import, pois) were built in parallel from
  base `b490547` and merged into `main` (`09fde92`, `63381d5`, `4732c5f`, `a8f30ac`)
  without touching each other's packages; their agent notes list files changed only
  inside their own package and tests (`.claude/agent-notes/*.md`).
- Contract gaps found while building were escalated and fixed by the integrator in
  `docs/api.md` (`9926204`, `8c3357e`, `0ef57d2`) or `__init__.py` (`e4fbb34`), not
  inside a feature branch.

## Consequences

- A feature that needs a new table or contract change cannot land it alone; it records
  the proposed change in its notes and the integrator applies it.
- `FEATURES` is the authority for which packages load (CLAUDE.md "Authorities").
