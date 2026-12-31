#!/usr/bin/env bash
# Capture controlled Prowlarr application-sync traffic against real
# applications, then tear the stack down. `run-capture.sh` records Sonarr and
# Radarr (Phase 1C.2c), `run-capture.sh readarr` Readarr alone. Every run
# starts from empty application state so the recorded resource IDs are reproducible.
set -euo pipefail

cd "$(dirname "$0")/../.."
APPS=("$@")
[ "${#APPS[@]}" -gt 0 ] || APPS=(sonarr radarr)
if [ "${APPS[*]}" = readarr ]; then
    # Indexers without a video category, which only Readarr is ever sent.
    export FIXTURE_CATEGORIES="${FIXTURE_CATEGORIES:-3030,7020}"
    export CAPTURE_OUT="${CAPTURE_OUT:-tests/fixtures/prowlarr_sync_readarr}"
fi
export CAPTURE_APPS="${APPS[*]}"
export PROWLARR_PORT="${PROWLARR_PORT:-19696}"
export PROWLARR_URL="${PROWLARR_URL:-http://127.0.0.1:${PROWLARR_PORT}}"
COMPOSE=(docker compose -f docker/capture/compose.yaml)

export PROWLARR_API_KEY="${PROWLARR_API_KEY:-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa}"
export SONARR_API_KEY="${SONARR_API_KEY:-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb}"
export RADARR_API_KEY="${RADARR_API_KEY:-cccccccccccccccccccccccccccccccc}"
export READARR_API_KEY="${READARR_API_KEY:-dddddddddddddddddddddddddddddddd}"

"${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
rm -rf docker/capture/runtime
python3 docker/capture/arr_conf.py docker/capture/runtime prowlarr "${APPS[@]}"
mkdir -p docker/capture/runtime/out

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

"${COMPOSE[@]}" up -d --force-recreate prowlarr "${APPS[@]}"

echo "waiting for prowlarr and ${APPS[*]}"
declare -A PORTS=([sonarr]=18989 [radarr]=17878 [readarr]=18787)
for port in "$PROWLARR_PORT" $(for app in "${APPS[@]}"; do echo "${PORTS[$app]}"; done); do
    until curl -fsS -m 3 -o /dev/null "http://127.0.0.1:${port}/ping"; do sleep 2; done
done

python3 docker/capture/capture.py
