# Thermocline

A private dive log built around an oceanographer's map.

```sh
brew install autoconf automake libtool pkg-config   # macOS, once
scripts/build-libdc.sh                              # builds libdivecomputer into vendor/
uv sync
uv run flask --app thermocline import-shearwater ~/Downloads/your-shearwater-export.db
uv run flask --app thermocline run --port 8787
```

Then open http://127.0.0.1:8787. See `docs/RESUME.md` for status and `docs/api.md` for
the API.
