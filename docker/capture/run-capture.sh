#!/usr/bin/env bash
# Phase 1C.2c: capture controlled Prowlarr application-sync traffic against
# real Sonarr and Radarr, then tear the stack down. Every run starts from empty
# application state so the recorded resource IDs are reproducible.
set -euo pipefail

cd "$(dirname "$0")/../.."
COMPOSE=(docker compose -f docker/capture/compose.yaml)

export PROWLARR_API_KEY="${PROWLARR_API_KEY:-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa}"
export SONARR_API_KEY="${SONARR_API_KEY:-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb}"
export RADARR_API_KEY="${RADARR_API_KEY:-cccccccccccccccccccccccccccccccc}"

"${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
rm -rf docker/capture/runtime
python3 docker/capture/arr_conf.py docker/capture/runtime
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

"${COMPOSE[@]}" up -d --force-recreate

echo "waiting for prowlarr, sonarr, and radarr"
for port in 19696 18989 17878; do
    until curl -fsS -m 3 -o /dev/null "http://127.0.0.1:${port}/ping"; do sleep 2; done
done

python3 docker/capture/capture.py
