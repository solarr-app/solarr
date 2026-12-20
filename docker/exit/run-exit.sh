#!/usr/bin/env bash
# Phase 1D exit dossier: build the workspace wheels, bring up the exit stack
# (controlled Torznab and Newznab fixtures, a real qBittorrent, a real
# SABnzbd against the fixture's own NNTP server, and Solarr), run the
# dossier, and tear everything down. A non-zero exit prints the stack logs.
set -euo pipefail

cd "$(dirname "$0")/../.."
COMPOSE=(docker compose -f docker/exit/compose.yaml)
DRIVER=docker/exit/dossier.py

if [ "$#" -gt 1 ]; then
    echo "usage: $0 [--restart]" >&2
    exit 2
fi
if [ "$#" -eq 1 ]; then
    if [ "$1" != "--restart" ]; then
        echo "usage: $0 [--restart]" >&2
        exit 2
    fi
    DRIVER=docker/exit/restart.py
fi

"${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
rm -rf docker/dist docker/exit/runtime
UV_CACHE_DIR=.uv-cache uv build --all-packages -o docker/dist
python3 docker/qbt_conf.py docker/exit/runtime/qbt-config
python3 docker/exit/sab_conf.py docker/exit/runtime/sab-config

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then
        echo "=== dossier failed (exit $status); container logs follow ==="
        "${COMPOSE[@]}" logs --tail 120 || true
    fi
    "${COMPOSE[@]}" down -v --remove-orphans || true
    exit "$status"
}
trap cleanup EXIT

"${COMPOSE[@]}" up -d --build --force-recreate
python3 "$DRIVER"
