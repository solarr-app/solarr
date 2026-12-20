#!/usr/bin/env bash
# Phase 2 slice 2.2 acceptance: point stock Overseerr, Bazarr, Recyclarr, and
# the Notifiarr client at Solarr's compatibility surfaces and run each tool's own
# connection test. No Sonarr and no Radarr in this stack.
set -euo pipefail

cd "$(dirname "$0")/../.."
COMPOSE=(docker compose -f docker/compat-verify/compose.yaml)
RUNTIME=docker/compat-verify/runtime
BUILD_CACHE="$(mktemp -d)"

if [ "${VERIFY_NETWORK_MODE:-}" = "host" ]; then
    COMPOSE+=(-f docker/compat-verify/compose.host.yaml)
    export SOLARR_URL=http://127.0.0.1:8989
    export SOLARR_VERIFY_PORT=8989 OVERSEERR_VERIFY_PORT=5055
    export BAZARR_VERIFY_PORT=6767 NOTIFIARR_VERIFY_PORT=5454
fi

export SOLARR_API_KEY="${SOLARR_API_KEY:-verify-key}"
export OVERSEERR_API_KEY="${OVERSEERR_API_KEY:-dddddddddddddddddddddddddddddddd}"
export BAZARR_API_KEY="${BAZARR_API_KEY:-eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee}"
export NOTIFIARR_API_KEY="${NOTIFIARR_API_KEY:-ffffffffffffffffffffffffffffffff}"
export FIXTURE_API_KEY="${FIXTURE_API_KEY:-fixture-key}"
export FIXTURE_TMDB_TOKEN="${FIXTURE_TMDB_TOKEN:-fixture-tmdb-token}"
# Every tool talks to the one Solarr, each surface on its own path prefix. The
# API key is Solarr's own: one host, one credential, two surfaces.
export SONARR_TARGET_HOST=solarr RADARR_TARGET_HOST=solarr
export SONARR_TARGET_PORT=8989 RADARR_TARGET_PORT=8989
export SONARR_TARGET_BASE=/sonarr RADARR_TARGET_BASE=/radarr
export SONARR_API_KEY="$SOLARR_API_KEY" RADARR_API_KEY="$SOLARR_API_KEY"

cleanup() {
    status=$?
    rm -rf "$BUILD_CACHE"
    if [ "$status" -ne 0 ]; then
        echo "=== verification failed (exit $status); container logs follow ==="
        "${COMPOSE[@]}" logs --tail 80 || true
    fi
    "${COMPOSE[@]}" down -v --remove-orphans || true
    exit "$status"
}
trap cleanup EXIT

"${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
rm -rf "$RUNTIME" docker/dist
UV_CACHE_DIR="$BUILD_CACHE" uv build --all-packages -o docker/dist
# Created before the stack starts so the bind mounts belong to this user, not
# to root by way of Docker creating them.
# A root folder has to exist before it can be added.
mkdir -p "$RUNTIME/solarr" "$RUNTIME/media/tv" "$RUNTIME/media/movies" "$RUNTIME/downloads" "$RUNTIME/out"
python3 docker/compat-capture/seed.py "$RUNTIME"
python3 docker/compat-verify/prepare_settings.py "$RUNTIME"
python3 docker/qbt_conf.py "$RUNTIME/qbt-config"
python3 docker/compat-verify/make_media.py "$RUNTIME"

"${COMPOSE[@]}" up -d --build --force-recreate

echo "waiting for solarr, overseerr, and bazarr"
until curl -fsS -m 3 -o /dev/null -H "X-Api-Key: $SOLARR_API_KEY" \
    "http://127.0.0.1:${SOLARR_VERIFY_PORT:-38989}/api/v1/health"; do sleep 3; done
for port in "${OVERSEERR_VERIFY_PORT:-35055}" "${BAZARR_VERIFY_PORT:-36767}" \
    "${NOTIFIARR_VERIFY_PORT:-35454}"; do
    until curl -fsS -m 3 -o /dev/null "http://127.0.0.1:${port}/"; do sleep 3; done
done

# Slice 2.3's acceptance is about content: an empty library would let both
# "Overseerr shows the library" and "Bazarr enumerates it" pass by answering
# nothing. Seeded through the native API, before either tool is asked to read.
python3 docker/compat-verify/seed_library.py

# Same reason as the capture stack: Overseerr's wizard only admits a Plex or
# Jellyfin account, so its own schema gets the administrator row directly.
"${COMPOSE[@]}" stop overseerr
python3 docker/compat-capture/seed_overseerr_admin.py "$RUNTIME/overseerr/db/db.sqlite3"
"${COMPOSE[@]}" start overseerr
until curl -fsS -m 3 -o /dev/null \
    "http://127.0.0.1:${OVERSEERR_VERIFY_PORT:-35055}/"; do sleep 3; done

python3 docker/compat-verify/verify.py
