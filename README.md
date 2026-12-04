# Thermocline

A private dive log built around an oceanographer's map.

```sh
brew install autoconf automake libtool pkg-config   # macOS, once
scripts/build-libdc.sh                              # builds libdivecomputer into vendor/
uv sync
uv run flask --app thermocline import-shearwater ~/Downloads/your-shearwater-export.db
scripts/serve.sh                                    # starts the app in the background
```

`scripts/serve.sh` prints the address to open (http://localhost on the port in `DEFAULT_PORT`,
`src/thermocline/__init__.py`) and logs to `instance/server.log`; `scripts/stop.sh` stops it.
Both take another port as an argument. The database backs itself up once a day while the app is in
use and before every import (`instance/backups/`; `uv run flask --app thermocline backup` for
one now). Your whole log can always leave: Logbook → Export for Subsurface (or
`uv run flask --app thermocline export-subsurface log.ssrf`) writes a file Subsurface opens.
See `docs/RESUME.md` for status and `docs/api.md` for
the API.

The hosted app (ADR 0054) runs as a container image: gunicorn serving the app, with
libdivecomputer built in. The database lives in `/app/instance`, so mount a folder there:

```sh
docker build -t thermocline .
scripts/smoke-image.sh thermocline        # what CI checks in every build
docker run -p 8787:8787 -v "$PWD/instance:/app/instance" thermocline
```

CI (`.github/workflows/ci.yml`) runs pytest with libdivecomputer built, `ruff check`,
`ruff format --check` and the `node --test` suites (map, logbook, sign-in) on every push and
pull request. It also
builds and smoke-tests the ARM image.
