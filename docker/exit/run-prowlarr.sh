#!/usr/bin/env bash
# Phase 1D exit dossier, second half: drive a real Prowlarr's application
# sync against Solarr's own compatibility surfaces and tear the stack down.
set -euo pipefail

cd "$(dirname "$0")/../.."
COMPOSE=(docker compose -f docker/exit/prowlarr.yaml)

export PROWLARR_API_KEY="${PROWLARR_API_KEY:-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa}"

"${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
rm -rf docker/dist docker/exit/runtime/prowlarr
UV_CACHE_DIR="${UV_CACHE_DIR:-.uv-cache}" uv build --all-packages -o docker/dist
python3 docker/capture/arr_conf.py docker/exit/runtime

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then
        echo "=== prowlarr run failed (exit $status); container logs follow ==="
        "${COMPOSE[@]}" logs --tail 120 || true
    fi
    "${COMPOSE[@]}" down -v --remove-orphans || true
    exit "$status"
}
trap cleanup EXIT

"${COMPOSE[@]}" up -d --build --force-recreate
python3 docker/exit/prowlarr_live.py
