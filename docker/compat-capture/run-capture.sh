#!/usr/bin/env bash
# Phase 2 slice 2.0: capture stock Overseerr, Bazarr, Recyclarr, and Notifiarr
# traffic against real Sonarr and Radarr, then tear the stack down. Every run
# starts from empty state so the recorded resource IDs are reproducible.
set -euo pipefail

cd "$(dirname "$0")/../.."
COMPOSE=(docker compose -f docker/compat-capture/compose.yaml)
RUNTIME=docker/compat-capture/runtime

export SONARR_API_KEY="${SONARR_API_KEY:-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb}"
export RADARR_API_KEY="${RADARR_API_KEY:-cccccccccccccccccccccccccccccccc}"
export OVERSEERR_API_KEY="${OVERSEERR_API_KEY:-dddddddddddddddddddddddddddddddd}"
export BAZARR_API_KEY="${BAZARR_API_KEY:-eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee}"
# Notifiarr's client is inert without a real notifiarr.com account key; the
# capture records that as a blocker rather than pretending otherwise.
export NOTIFIARR_API_KEY="${NOTIFIARR_API_KEY:-ffffffffffffffffffffffffffffffff}"
export RECORDER_BLOCKED=""

"${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
rm -rf "$RUNTIME"
python3 docker/capture/arr_conf.py "$RUNTIME" sonarr radarr
python3 docker/compat-capture/seed.py "$RUNTIME"

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then
        echo "=== capture failed (exit $status); container logs follow ==="
        "${COMPOSE[@]}" logs --tail 60 || true
    fi
    "${COMPOSE[@]}" down -v --remove-orphans || true
    exit "$status"
}
trap cleanup EXIT

"${COMPOSE[@]}" up -d --force-recreate

echo "waiting for sonarr, radarr, overseerr, bazarr, and notifiarr"
for port in 28989 27878 25055 26767 25454; do
    until curl -fsS -m 3 -o /dev/null "http://127.0.0.1:${port}/"; do sleep 3; done
done

# Overseerr's setup wizard only admits a Plex or Jellyfin account, which this
# stack has no business owning. Overseerr's own schema gets the admin row
# instead, written while Overseerr is stopped so it is read on next start. The
# tool itself is unmodified.
"${COMPOSE[@]}" stop overseerr
python3 docker/compat-capture/seed_overseerr_admin.py "$RUNTIME/overseerr/db/db.sqlite3"
"${COMPOSE[@]}" start overseerr
until curl -fsS -m 3 -o /dev/null "http://127.0.0.1:25055/"; do sleep 3; done

python3 docker/compat-capture/drive.py
