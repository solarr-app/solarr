#!/usr/bin/env bash
# Managed plugins in the real image: build it, add a plugin from a mounted
# folder with `solarr plugin add`, restart, and check that the host offers it.
# Then save a connection with a secret, update the plugin to a version with a
# new settings version, restart, roll back and restart again; each time the
# saved secret must still reach the plugin, which says which version it is.
#
# Then upgrade Solarr as docs/installation.md says: build the next image under
# a second tag, run `plugin check` from it while the first container still
# answers, and switch over. Last, delete the plugin's install folder, keeping
# plugins.json as a restore of only that file would, and restart: the plugin
# must come back. Ends with "managed plugins: OK".
#
# The containers have no network, so the install proves the image's git and uv
# work offline for a local folder. Everything the run makes (the containers,
# the data volume, both image tags and the plugin source) is removed on exit,
# whether it passed or not.
set -euo pipefail

cd "$(dirname "$0")/../.."
RUN="solarr-plugin-verify-$(date +%s)-$$"
IMAGE="$RUN:latest"
# The next release: the same checkout built as another version of Solarr.
NEXT_IMAGE="$RUN:next"
NEXT_VERSION="99.0.0"
VOLUME="$RUN-data"
SOURCES="$(mktemp -d)"
PLUGIN_ID="org.example.verify-notifier"
export SOLARR_API_KEY="plugin-verify-key"
VERIFY_SECRET="verify-secret-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
export VERIFY_SECRET

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then
        echo "=== plugin verification failed (exit $status); container logs follow ==="
        docker logs --tail 80 "$RUN" 2>&1 || true
    fi
    docker rm --force "$RUN" "$RUN-check" >/dev/null 2>&1 || true
    docker volume rm "$VOLUME" >/dev/null 2>&1 || true
    docker image rm "$IMAGE" "$NEXT_IMAGE" >/dev/null 2>&1 || true
    rm -rf "$SOURCES"
    exit "$status"
}
trap cleanup EXIT

wait_until_healthy() {
    echo "waiting for solarr"
    for _ in $(seq 90); do
        state="$(docker inspect --format '{{.State.Health.Status}}' "$RUN")"
        if [ "$state" = "healthy" ]; then
            return 0
        fi
        sleep 2
    done
    echo "solarr did not become healthy (last state: $state)" >&2
    return 1
}

# A notifier project with an in-tree build backend, so building it needs no
# index: write_source VERSION SETTINGS_VERSION. Its probe answers its version
# and whether the token it was given is VERIFY_SECRET, without the token. The
# same arguments always write the same files.
write_source() {
    uv run python tools/verify_managed_plugins.py source "$SOURCES" "$1" "$2"
    chmod -R a+rX "$SOURCES"
}

# api METHOD PATH: one native API call from inside the container, body on stdin.
api() {
    docker exec --interactive --env SOLARR_API_KEY "$RUN" python -c '
import os, sys, urllib.error, urllib.request
data = sys.stdin.read().encode() or None
request = urllib.request.Request(
    "http://127.0.0.1:8989" + sys.argv[2],
    data=data,
    method=sys.argv[1],
    headers={"X-Api-Key": os.environ["SOLARR_API_KEY"], "Content-Type": "application/json"},
)
try:
    print(urllib.request.urlopen(request, timeout=30).read().decode())
except urllib.error.HTTPError as error:
    print(error.read().decode())
    sys.exit(1)
' "$1" "$2"
}

# probe VERSION SETTINGS_VERSION: the saved connection's secret reaches that
# version of the plugin. Settings are converted or restored just after start,
# so the check is retried until they are.
probe() {
    body="{\"plugin_id\": \"$PLUGIN_ID\", \"config_schema_version\": $2, \"configuration\": {},"
    body="$body \"instance_key\": \"verify\", \"retain_secret_fields\": [\"token\"]}"
    answer=""
    for _ in $(seq 60); do
        if answer="$(api POST /api/v1/notifiers/test <<<"$body")" \
            && grep -q "\"ok\":true" <<<"${answer// /}" \
            && grep -q "$1 token matches" <<<"$answer"; then
            echo "$answer"
            return 0
        fi
        sleep 1
    done
    echo "the saved secret did not reach plugin version $1: $answer" >&2
    return 1
}

# installed KEY: that value of the one managed plugin, empty when it has none.
installed() {
    docker exec "$RUN" sh -c 'solarr plugin installed | python -c "
import json, sys
(entry,) = json.load(sys.stdin)
print(entry.get(sys.argv[1]) or \"\")
" "$0"' "$1"
}

write_source 1.0.0 1

# start IMAGE: the Solarr container, on the data volume and the plugin source.
start() {
    docker run --detach --name "$RUN" --network none \
        --env SOLARR_API_KEY \
        --volume "$VOLUME:/data" \
        --volume "$SOURCES:/plugin-src:ro" \
        "$1" >/dev/null
    wait_until_healthy
}

docker build --file docker/app.Dockerfile --tag "$IMAGE" .
docker volume create "$VOLUME" >/dev/null
start "$IMAGE"

echo "=== plugin add ==="
added="$(docker exec "$RUN" solarr plugin add /plugin-src/verify-notifier --yes)"
echo "$added"
grep -q "$PLUGIN_ID" <<<"$added"

echo "=== restart ==="
docker restart "$RUN" >/dev/null
wait_until_healthy

echo "=== plugin installed ==="
docker exec "$RUN" solarr plugin installed | tee /dev/stderr | grep -q '"verify-notifier"'

echo "=== plugin --kind notifier ==="
listed="$(docker exec --env SOLARR_URL=http://127.0.0.1:8989 "$RUN" solarr plugin --kind notifier)"
echo "$listed"
grep -q "$PLUGIN_ID" <<<"$listed"

echo "=== save a connection with a secret ==="
printf '{"key": "verify", "name": "Verify", "plugin_id": "%s", "configuration": {"token": "%s"}}' \
    "$PLUGIN_ID" "$VERIFY_SECRET" | api POST /api/v1/notifiers >/dev/null
probe 1.0.0 1

echo "=== plugin update to settings version 2 ==="
write_source 2.0.0 2
updated="$(docker exec "$RUN" solarr plugin update verify-notifier --yes)"
echo "$updated"
grep -q '"updated"' <<<"$updated"
docker restart "$RUN" >/dev/null
wait_until_healthy
probe 2.0.0 2

echo "=== plugin rollback ==="
rolled_back="$(docker exec "$RUN" solarr plugin rollback verify-notifier 2>&1)"
echo "$rolled_back"
grep -q "since the update are lost" <<<"$rolled_back"
docker restart "$RUN" >/dev/null
wait_until_healthy
probe 1.0.0 1
# Solarr's own log is the files under /data/logs; the container's output is uvicorn's.
logs() {
    docker exec "$RUN" sh -c 'cat /data/logs/*'
    docker logs "$RUN" 2>&1
}
log_text="$(logs)"
grep -q "restored its version 1 settings" <<<"$log_text"

echo "=== upgrade: build the next image under a second tag ==="
docker build --file docker/app.Dockerfile --build-arg SOLARR_VERSION="$NEXT_VERSION" \
    --tag "$NEXT_IMAGE" .
next_version="$(docker run --rm --network none "$NEXT_IMAGE" \
    python -c 'import importlib.metadata; print(importlib.metadata.version("solarr"))')"
if [ "$next_version" != "$NEXT_VERSION" ]; then
    echo "the next image is Solarr $next_version, not $NEXT_VERSION" >&2
    exit 1
fi

echo "=== plugin check from the next image, the first container still running ==="
list_before="$(docker exec "$RUN" sha256sum /data/plugins/plugins.json)"
checked="$(docker run --rm --name "$RUN-check" --network none \
    --volume "$VOLUME:/data" \
    --volume "$SOURCES:/plugin-src:ro" \
    "$NEXT_IMAGE" solarr plugin check)"
echo "$checked"
grep -q '"name": "verify-notifier", "ok": true' <<<"$checked"
if [ "$(docker exec "$RUN" sha256sum /data/plugins/plugins.json)" != "$list_before" ]; then
    echo "plugin check changed plugins.json" >&2
    exit 1
fi
probe 1.0.0 1

echo "=== switch over to the next image ==="
docker rm --force "$RUN" >/dev/null
start "$NEXT_IMAGE"
probe 1.0.0 1

echo "=== restore only plugins.json: delete the install folder and restart ==="
# A plugin from a folder of your own comes back only from the same contents.
write_source 1.0.0 1
site="$(installed path)"
folder="$(dirname "$site")"
docker exec "$RUN" rm -rf "$folder"
docker exec "$RUN" test ! -e "$folder"
docker restart "$RUN" >/dev/null
wait_until_healthy
docker exec "$RUN" test -d "$site"
probe 1.0.0 1
problem="$(installed problem)"
if [ -n "$problem" ]; then
    echo "plugin installed names a problem after the restart: $problem" >&2
    exit 1
fi
log_text="$(logs)"
if ! grep -q "rebuilding managed plugin verify-notifier 1.0.0" <<<"$log_text"; then
    echo "the log does not name the rebuild" >&2
    exit 1
fi
if grep -qF "$VERIFY_SECRET" <<<"$log_text"; then
    echo "the saved secret appears in the log" >&2
    exit 1
fi

echo "managed plugins: OK"
