#!/usr/bin/env bash
# Build the workspace wheels, bring up the tracer stack, run the tracer,
# and tear everything down. Any non-zero exit leaves the stack logs printed.
set -euo pipefail

cd "$(dirname "$0")/.."
COMPOSE=(docker compose -f docker/compose.yaml)

rm -rf docker/dist docker/runtime
UV_CACHE_DIR=.uv-cache uv build --all-packages -o docker/dist
python3 docker/qbt_conf.py docker/runtime/qbt-config

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then
        echo "=== tracer failed (exit $status); container logs follow ==="
        "${COMPOSE[@]}" logs --tail 100 || true
    fi
    "${COMPOSE[@]}" down -v --remove-orphans || true
    exit "$status"
}
trap cleanup EXIT

"${COMPOSE[@]}" up -d --build --force-recreate
python3 docker/tracer.py
