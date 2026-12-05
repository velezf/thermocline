# syntax=docker/dockerfile:1
# thermocline's container image (ADR 0054): gunicorn serving the app, with libdivecomputer.
#
#   docker build -t thermocline .
#   docker run -p 8787:8787 -v "$PWD/instance:/app/instance" thermocline
#
# 8787 is DEFAULT_PORT (src/thermocline/__init__.py). The database lives in /app/instance, a
# volume owned by uid 10001. Secrets come from the environment, never from the image.
# What the build may see: .dockerignore (an allowlist). scripts/smoke-image.sh checks the result.

ARG PYTHON_IMAGE=python:3.12-slim-trixie

# 1. libdivecomputer, built by the repo's own script at its pinned LIBDC_COMMIT.
FROM ${PYTHON_IMAGE} AS libdc
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      autoconf automake libtool pkg-config build-essential git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY scripts/build-libdc.sh scripts/
RUN bash scripts/build-libdc.sh

# 2. The locked dependencies, then the app itself, into /app/.venv. uv's version is kept the
# same as setup-uv's in .github/workflows/ci.yml.
FROM ${PYTHON_IMAGE} AS app
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project
COPY . /app
# Installed in place (uv's default), so the app finds its instance folder at /app/instance.
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev

# 3. What runs: no build tools and no uv, as an unprivileged user.
FROM ${PYTHON_IMAGE}
# Links the public GHCR package to this repo (ADR 0054).
LABEL org.opencontainers.image.source="https://github.com/velezf/thermocline"
RUN useradd --system --create-home --uid 10001 --shell /usr/sbin/nologin thermocline
COPY --from=libdc /build/vendor/libdc-install/lib/ /opt/libdc/lib/
COPY --from=app /app /app
RUN mkdir /app/instance && chown thermocline:thermocline /app/instance
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    THERMOCLINE_LIBDC=/opt/libdc/lib/libdivecomputer.so
USER thermocline
WORKDIR /app
EXPOSE 8787
CMD ["gunicorn", "--config", "gunicorn.conf.py", "thermocline:create_app()"]
