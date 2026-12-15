# thermocline

A private, map-first scuba dive log: Shearwater Cloud database import (parsed with
Subsurface's libdivecomputer), dive sites on an ocean map with sea temperature, currents,
water clarity, wrecks/dive spots and live ships, plus a classic logbook page and journal
for every dive. Shared conventions: `~/code/CLAUDE.md` (cite, don't restate; hollow
checks; repo hygiene). Live status and next steps: `docs/RESUME.md`. Decisions: `docs/adr/`.

## Authorities (state once, cite everywhere)

| Fact | Authority |
|---|---|
| Tables, columns, storage units | `src/thermocline/schema.sql` |
| Changes to an existing database | `src/thermocline/migrations/` (one numbered module per change; schema.sql must equal their result) |
| HTTP routes, JSON shapes, CLI commands, route ownership | `docs/api.md` |
| Display-unit conversion | `src/thermocline/static/js/units.js` |
| Theme colours | `src/thermocline/static/css/base.css` `:root` |
| Dev server port | `DEFAULT_PORT` in `src/thermocline/__init__.py` |
| libdivecomputer version | `LIBDC_COMMIT` in `scripts/build-libdc.sh` |
| Feature packages loaded by the app | `FEATURES` in `src/thermocline/__init__.py` |
| Who is signed in; the owner every owned query filters by | `current_owner()` in `src/thermocline/auth/__init__.py` |
| What one account may see of another's dives (ADRs 0057, 0065) | `src/thermocline/buddies/access.py` |
| Where the app is served (WebAuthn origin and RP ID, links, cookie) | `ORIGIN` read in `src/thermocline/auth/config.py` |
| What an import's worker process is given and may do (limits, seccomp filter) | `src/thermocline/importers/sandbox.py` |
| Checks every merge must pass; the deploy job's gates | `.github/workflows/ci.yml` |
| AWS names: stacks, domain, image, deploy document, budget | `infra/thermocline_infra/names.py` |
| AMI, CDK qualifier and boundary, cost center | `infra/cdk.json` |
| What runs on the server and how a deploy goes (ADR 0060) | `deploy/install.sh` |
| How a database is put on the server or restored there | `deploy/restore.sh` |
| When the host updates itself and reboots; the check that the site is up (ADR 0061) | `deploy/os-update.sh`, `deploy/systemd/thermocline-os-update.timer`; `.github/workflows/uptime.yml` |
| Headers on every response | `BROWSER_HEADERS` in `src/thermocline/__init__.py` |
| How temperature by depth is worked out; what counts as a thermocline (ADR 0063) | the constants in `src/thermocline/static/js/logbook/thermocline.js` |
| What the IAM policies must allow and refuse; the simulator's last answers | `infra/thermocline_infra/iam_simulation.py`; `infra/iam/simulation.json` |
| What goes into the container image | `.dockerignore` (an allowlist); server settings `gunicorn.conf.py` |

## Working here

- `uv sync`, then `uv run pytest`. Tests marked `libdc` skip unless the library is built
  (`scripts/build-libdc.sh`). The CDK app is its own uv project: `cd infra && uv sync && uv run
  pytest` (needs Node). After changing `infra/iam/*.json` or the stacks, run the policy
  simulation again (`infra/iam/README.md` "Checks"); its tests fail until you do.
- Run: `scripts/serve.sh` (background, on `DEFAULT_PORT`, log in `instance/server.log`);
  stop: `scripts/stop.sh`. Both take a port argument. In the foreground:
  `uv run flask --app thermocline run --port <DEFAULT_PORT>`.
- Each feature package owns its routes (see `docs/api.md`) and plugs in through its own
  `init_app(app)`; adding a feature never edits another feature's files.
- Your dive data lives in `instance/` and is gitignored. Never commit a Shearwater export
  or the app database; test fixtures carry only the few dives they need.
- Tests never touch the network (`NETWORK_ENABLED` false in `tests/conftest.py`); every
  outbound client takes an injectable session so tests use recorded fixtures.
