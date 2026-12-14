FROM oven/bun:1 AS frontend-build

WORKDIR /app

COPY package.json bun.lock /app/
COPY frontend/package.json /app/frontend/

WORKDIR /app/frontend

RUN bun install

COPY ./frontend /app/frontend

ARG VITE_API_URL=

RUN bun run build


# The environment is built here and only /app is carried over. Every dependency
# installs from a wheel, so no compiler is installed: a dependency that ever
# needs one fails this stage rather than growing the image.
FROM python:3.15-slim AS backend-build

# Ref: https://docs.astral.sh/uv/guides/integration/docker/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app/

# The dev group stays out: the tests and the linters run from a checkout, not
# in this image.
RUN --mount=from=ghcr.io/astral-sh/uv:0.11.17,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=backend/pyproject.toml,target=backend/pyproject.toml \
    uv sync --frozen --no-dev --no-install-workspace --package app

COPY ./backend/scripts /app/backend/scripts

COPY ./backend/pyproject.toml ./backend/alembic.ini /app/backend/

COPY ./backend/app /app/backend/app

COPY --from=frontend-build /app/backend/app/frontend /app/backend/app/frontend

# Editable, as before: the development stack syncs its sources into
# /app/backend and the environment has to read them there.
RUN --mount=from=ghcr.io/astral-sh/uv:0.11.17,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --package app


# The same tag as the stage above: the environment's interpreter is
# /usr/local/bin/python3.15 and has to be the same one.
FROM python:3.15-slim

# The version this image is, from the release tag (D553): baked so a running
# installation can say which version it is and whether a newer one exists.
# A build without the argument — a checkout's — is `dev`.
ARG DATAPLAYER_IMAGE_VERSION=dev

ENV PYTHONUNBUFFERED=1 \
    DATAPLAYER_IMAGE_VERSION=$DATAPLAYER_IMAGE_VERSION

# curl because every compose file's health check calls it, including the
# release files already downloaded, which pull this image as `latest`.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/

ENV PATH="/app/.venv/bin:$PATH"

# Two layers, so a change to the code alone leaves the environment's layer as it was.
COPY --from=backend-build /app/.venv /app/.venv

COPY --from=backend-build /app/backend /app/backend

WORKDIR /app/backend/

# One process: everything the lifespan builds is correct in one only (D124).
# Named rather than left to the default, which uvicorn reads from WEB_CONCURRENCY.
CMD ["fastapi", "run", "--workers", "1"]
