# syntax=docker/dockerfile:1
# Solarr image: installs the workspace wheels and their uv.lock-pinned
# dependencies into a clean, non-root runtime.
#
# By default it owns the whole build — the browser client and the wheels come
# from the repository checkout — so `docker compose up --build` from a fresh
# clone produces a host that serves its own web UI. Qualification stacks that
# already ran `uv build` pass `--build-arg WHEELS=prebuilt` and a `dist` build
# context holding those wheels instead, so the image they test is built from
# exactly the wheels they built.

ARG WHEELS=builder

FROM node:24.19.0-slim@sha256:a9f5f7c91a432850b2a8a7797adf5eadb6c733ceed61167806cee7ea7fbc29df AS node

FROM python:3.12-slim@sha256:2c941e860699f878900b0edc2403613c234d4b32eda3cc9fa7036991a2a63c4a AS python

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

FROM python AS uv

ENV UV_CACHE_DIR=/root/.cache/uv
RUN pip install uv==0.12.15

# The runtime's third-party dependencies, exactly as uv.lock pins them. Only
# the manifests are copied, so this layer survives every source edit.
FROM uv AS requirements

WORKDIR /src
COPY pyproject.toml uv.lock ./
COPY packages/parser/pyproject.toml packages/parser/
COPY packages/plugin-api/pyproject.toml packages/plugin-api/
COPY packages/sdk-python/pyproject.toml packages/sdk-python/
COPY packages/cli/pyproject.toml packages/cli/
RUN uv export --frozen --no-dev --no-emit-workspace -o /requirements.txt

FROM uv AS builder

# The wheel's Hatch build hook compiles the frontend, so the build stage needs
# the exact Node the workspace pins alongside Python.
COPY --from=node /usr/local /usr/local

# Match the packageManager pin used by the build hook without relying on a
# package-manager shim supplied by Vite+.
RUN npm install --global pnpm@11.22.0

# Versions come from git tags. Only this stage has the .git directory; the
# runtime image gets the finished wheels.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src

# Install the pnpm workspace from its manifests alone, so a source edit reuses
# node_modules; the hook's own `pnpm install` then has nothing left to do.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY frontend/package.json frontend/
RUN --mount=type=cache,target=/pnpm-store \
    pnpm install --frozen-lockfile --store-dir /pnpm-store

COPY . .

# Each package takes its version from the checkout's tags (docs/releasing.md).
# A tree without git metadata builds as 0.0.0 unless the version is passed.
ARG SOLARR_VERSION=
ARG SOLARR_PARSER_VERSION=
ARG SOLARR_PLUGIN_API_VERSION=
ARG SOLARR_CLI_VERSION=
ARG SOLARR_SDK_PYTHON_VERSION=

# `uv build` runs tools/hatch_build.py, which compiles frontend/ into
# src/solarr/web/client before the wheel is assembled. Files .dockerignore
# leaves out must not make the checkout look edited, or a release would build
# as a development version.
RUN --mount=type=cache,target=/root/.cache/uv \
    if git rev-parse --git-dir >/dev/null 2>&1; then \
        git ls-files -z --deleted | git update-index -z --skip-worktree --stdin; \
    fi \
    && for package in SOLARR SOLARR_PARSER SOLARR_PLUGIN_API SOLARR_CLI SOLARR_SDK_PYTHON; do \
        eval "version=\${${package}_VERSION}"; \
        if [ -n "$version" ]; then \
            export "SETUPTOOLS_SCM_PRETEND_VERSION_FOR_${package}=$version"; \
        fi; \
    done \
    && uv build --all-packages -o /dist

FROM scratch AS prebuilt
COPY --from=dist . /dist/

FROM ${WHEELS} AS wheels

FROM python AS runtime

# ffprobe reads what is inside each managed file (ADR-0070); Debian ships it
# only with the rest of ffmpeg. A host without it still runs, with a health
# warning while file analysis is on. `solarr plugin add` fetches plugins with
# git and installs them with uv, the one the uv stage pins.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ffmpeg git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /usr/local/bin/uv /usr/local/bin/uv

# uid 1000 matches the invoking user the bind-mounted stacks expect; compose
# `user:` still overrides it for hosts with another uid.
RUN useradd --uid 1000 --user-group --no-create-home --home-dir /data solarr \
    && mkdir -p /data /library \
    && chown solarr:solarr /data /library

COPY --from=requirements /requirements.txt /tmp/requirements.txt
RUN pip install --require-hashes --no-deps -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

RUN --mount=type=bind,from=wheels,source=/dist,target=/tmp/dist \
    pip install --no-deps /tmp/dist/*.whl

USER solarr
WORKDIR /data

# The listening port. The host-network topology changes it without restating
# the command, and the healthcheck follows it.
ENV SOLARR_HTTP_PORT=8989 \
    SOLARR_HTTP_HOST=0.0.0.0
# Managed plugins live on the data volume, so they survive a new image.
ENV SOLARR_PLUGINS_DIR=/data/plugins
EXPOSE 8989
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --start-interval=2s --retries=5 \
    CMD ["python", "-c", "import os, urllib.request; h = os.environ['SOLARR_HTTP_HOST']; urllib.request.urlopen('http://%s:%s/api/v1/session' % ('127.0.0.1' if h == '0.0.0.0' else h, os.environ['SOLARR_HTTP_PORT']), timeout=4)"]
CMD ["sh", "-c", "exec solarr --database /data/solarr.db serve --host \"$SOLARR_HTTP_HOST\" --port \"$SOLARR_HTTP_PORT\" --library-root /library"]
