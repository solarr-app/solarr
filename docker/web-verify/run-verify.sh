#!/usr/bin/env bash
# Phase 3 slice 3.5 qualification: the web client, driven as a person drives it,
# against the image the project distributes.
#
# Three browser engines each get a host that has never been configured, because
# "configure this host" is one of the journeys and a second run of it against an
# already configured host would assert nothing. The quality passes — automated
# accessibility, keyboard-only operation, the accessibility tree, and the
# pseudo-locale audit — plus the Tier 0 pass over the UI audit's live-run
# defects run against the host the Chromium journeys left behind, so they
# inspect a populated application rather than empty states. The scale
# measurement comes last, on its own host, because it fills the library with
# ten thousand targets nobody would want to read past.
set -euo pipefail

cd "$(dirname "$0")/../.."
PROJECT="${WEB_VERIFY_PROJECT:-solarr-web-verify}"
COMPOSE=(docker compose -p "$PROJECT" -f docker/web-verify/compose.yaml)
RUNTIME=docker/web-verify/runtime
BUILD_CACHE="$(mktemp -d)"

export SOLARR_API_KEY="${SOLARR_API_KEY:-verify-key}"
# The browsers sign in as an account (ADR-0054); the key stays with the seeding.
export SOLARR_USERNAME="${SOLARR_USERNAME:-verify-admin}"
export SOLARR_PASSWORD="${SOLARR_PASSWORD:-$(openssl rand -hex 16)}"
export FIXTURE_API_KEY="${FIXTURE_API_KEY:-fixture-key}"
export FIXTURE_TMDB_TOKEN="${FIXTURE_TMDB_TOKEN:-fixture-tmdb-token}"
BROWSERS="${WEB_VERIFY_BROWSERS:-chromium firefox webkit}"
SCALE_TARGETS="${WEB_VERIFY_SCALE_TARGETS:-10000}"
PORT="${WEB_VERIFY_PORT:-39989}"

# A host that cannot create veth pairs runs the same stack on its own network.
if [ "${VERIFY_NETWORK_MODE:-}" = "host" ]; then
    COMPOSE+=(-f docker/web-verify/compose.host.yaml)
    PORT=8989
fi

cleanup() {
    status=$?
    rm -rf "$BUILD_CACHE"
    if [ "$status" -ne 0 ]; then
        echo "=== web verification failed (exit $status); container logs follow ==="
        "${COMPOSE[@]}" logs --tail 80 || true
    fi
    "${COMPOSE[@]}" down -v --remove-orphans || true
    exit "$status"
}
trap cleanup EXIT

wait_for_host() {
    echo "waiting for solarr"
    until curl -fsS -m 3 -o /dev/null -H "X-Api-Key: $SOLARR_API_KEY" \
        "http://127.0.0.1:${PORT}/api/v1/health"; do sleep 2; done
}

# Every fresh host starts with no account, and the API key no longer opens a
# browser session once one exists: create the admin the browsers sign in as.
create_admin() {
    curl -fsS -m 10 -o /dev/null -X POST -H "X-Api-Key: $SOLARR_API_KEY" \
        -H "Content-Type: application/json" \
        --data-binary @<(python3 -c 'import json, os; print(json.dumps({"username": os.environ["SOLARR_USERNAME"], "password": os.environ["SOLARR_PASSWORD"], "role": "admin"}))') \
        "http://127.0.0.1:${PORT}/api/v1/users"
}

# A new host starts with default sources (ADR-0083). They would answer beside the
# fixtures and reach the internet, so the journeys start without them.
remove_default_sources() {
    local key
    for key in tmdb tvdb tvmaze; do
        curl -sS -m 10 -o /dev/null -X DELETE -H "X-Api-Key: $SOLARR_API_KEY" \
            "http://127.0.0.1:${PORT}/api/v1/metadata-providers/${key}"
    done
}

# A host with nothing on it, and content directories that really exist: a root
# folder the host cannot write to is refused, which is the right refusal and the
# wrong thing to discover halfway through a journey.
reset_host() {
    "${COMPOSE[@]}" stop solarr >/dev/null
    rm -rf "${RUNTIME:?}/solarr" "${RUNTIME:?}/media"
    mkdir -p "$RUNTIME/solarr" "$RUNTIME/media/movies" "$RUNTIME/media/shows" \
        "$RUNTIME/media/keyboard-only"
    "${COMPOSE[@]}" start solarr >/dev/null
    wait_for_host
    create_admin
    remove_default_sources
}

run_spec() {
    local browser="$1" mode="$2"
    echo "=== ${browser}: ${mode} ==="
    WEB_VERIFY_BROWSER="$browser" WEB_VERIFY_MODE="$mode" WEB_VERIFY_REQUIRE_LARGE_TARGET=1 \
        WEB_VERIFY_OUT="/work/out/${mode}-${browser}.json" \
        "${COMPOSE[@]}" run --rm browsers
}

"${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
rm -rf "$RUNTIME" docker/dist
# The sdist build hook runs pnpm install, which refuses to prune node_modules without a TTY unless CI is set.
CI=true UV_CACHE_DIR="$BUILD_CACHE" uv build --all-packages -o docker/dist
mkdir -p "$RUNTIME/solarr" "$RUNTIME/media/movies" "$RUNTIME/media/shows" \
    "$RUNTIME/media/keyboard-only" "$RUNTIME/downloads" "$RUNTIME/out" "$RUNTIME/fixture"
# One certificate per run, for the artwork surface alone: the host refuses to
# fetch a provider's image over plain HTTP, so without TLS the only thing the
# run could prove about artwork is that the refusal works. It is trusted by
# the Solarr container and by nothing else.
mkdir -p "$RUNTIME/tls"
openssl req -x509 -newkey rsa:2048 -nodes -days 2 \
    -keyout "$RUNTIME/tls/fixture.key" -out "$RUNTIME/tls/fixture.crt" \
    -subj "/CN=solarr-fixture" \
    -addext "subjectAltName=DNS:fixture,DNS:localhost,IP:127.0.0.1" >/dev/null 2>&1
chmod 644 "$RUNTIME/tls/fixture.key" "$RUNTIME/tls/fixture.crt"

python3 docker/qbt_conf.py "$RUNTIME/qbt-config"
python3 docker/compat-verify/make_media.py "$RUNTIME"

"${COMPOSE[@]}" up -d --build --force-recreate
wait_for_host
create_admin
remove_default_sources

first=1
for browser in $BROWSERS; do
    [ "$first" = 1 ] || reset_host
    first=0
    run_spec "$browser" journeys
    run_spec "$browser" failures
    # The quality passes want a configured, populated host, and the Chromium
    # journeys just made one. Running them once is deliberate: axe, the tab
    # order and the pseudo-locale audit are statements about the document, and
    # the document does not change per engine.
    if [ "$browser" = chromium ]; then
        SOLARR_URL="http://127.0.0.1:${PORT}" python3 docker/web-verify/seed_scale.py --large-target
        run_spec "$browser" quality
        # Tier 0 of the UI audit, on the same populated host: what the tab is
        # called, what heads a target, what the console says, and what is on
        # screen while the reads are slow. All statements about a rendered
        # page, so none of them can be made by the unit suite.
        run_spec "$browser" tier0
    fi
done

reset_host
echo "seeding ${SCALE_TARGETS} synthetic targets"
SOLARR_URL="http://127.0.0.1:${PORT}" python3 docker/web-verify/seed_scale.py "$SCALE_TARGETS"
run_spec chromium scale

echo "evidence written to ${RUNTIME}/out"
ls -l "$RUNTIME/out"
