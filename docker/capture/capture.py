"""Drive a controlled Prowlarr through its application-sync operations.

``CAPTURE_APPS`` names the applications recorded, ``sonarr radarr`` by default.

Phase 1C.2c requires the Sonarr/Radarr indexer contract to be characterized
from observed traffic rather than guessed (ADR-0018 gate, ADR-0020 Decision 2).
This driver runs on the host, talks only to Prowlarr's own API, and lets
Prowlarr generate every Sonarr/Radarr request itself. The recording proxy in
front of the real Sonarr and Radarr writes the exchanges; this script slices
that journal into one fixture file per scenario.

Scenarios, in order:

1. ``applications_test`` — Prowlarr tests an unsaved application configuration
2. ``sync_create`` — application added with ``fullSync``; Prowlarr reads the
   remote schema and existing indexers, then creates its own
3. ``sync_resync_noop`` — a full resync with both indexers already present
4. ``sync_update`` — a Prowlarr-side indexer edit propagates as a remote update
5. ``sync_delete`` — removing the Prowlarr indexer removes the remote one
6. ``force_save_retry`` — a Prowlarr URL the application cannot validate, so
   the remote save fails and Prowlarr retries the documented way

Stdlib only; no Solarr import. Nothing in this file is production code.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any, NamedTuple

PROWLARR = os.environ.get("PROWLARR_URL", "http://127.0.0.1:19696")
PROWLARR_KEY = os.environ.get("PROWLARR_API_KEY", "a" * 32)
PROWLARR_INTERNAL = os.environ.get("PROWLARR_INTERNAL_URL", "http://prowlarr:9696")
FIXTURE_TORZNAB = os.environ.get("FIXTURE_TORZNAB_URL", "http://fixture:9080")
FIXTURE_NEWZNAB = os.environ.get("FIXTURE_NEWZNAB_URL", "http://newznab:9081")
FIXTURE_KEY = os.environ.get("FIXTURE_API_KEY", "fixture-key")
JOURNAL = os.environ.get("RECORDER_JOURNAL", "docker/capture/runtime/out/traffic.jsonl")
OUT_DIR = os.environ.get("CAPTURE_OUT", "tests/fixtures/prowlarr_sync")
UNREACHABLE_PROWLARR = "http://prowlarr.invalid:9696"


class Application(NamedTuple):
    implementation: str
    base_url: str
    api_key: str
    host_port: int
    api: str = "v3"


KNOWN = {
    "sonarr": Application(
        "Sonarr",
        os.environ.get("SONARR_INTERNAL_URL", "http://recorder:8989"),
        os.environ.get("SONARR_API_KEY", "b" * 32),
        18989,
    ),
    "radarr": Application(
        "Radarr",
        os.environ.get("RADARR_INTERNAL_URL", "http://recorder:7878"),
        os.environ.get("RADARR_API_KEY", "c" * 32),
        17878,
    ),
    "readarr": Application(
        "Readarr",
        os.environ.get("READARR_INTERNAL_URL", "http://recorder:8787"),
        os.environ.get("READARR_API_KEY", "d" * 32),
        18787,
        "v1",
    ),
}
APPS = {name: KNOWN[name] for name in os.environ.get("CAPTURE_APPS", "sonarr radarr").split()}


class ProwlarrError(RuntimeError):
    pass


def call(method: str, path: str, payload: object | None = None, *, params: str = "") -> Any:
    url = f"{PROWLARR}{path}" + (f"?{params}" if params else "")
    body = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=body, method=method)
    request.add_header("X-Api-Key", PROWLARR_KEY)
    if body is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise ProwlarrError(f"{method} {url} -> {error.code}: {detail[:800]}") from error
    if not raw:
        return None
    return json.loads(raw)


def schema_entry(entries: list[dict[str, Any]], implementation: str) -> dict[str, Any]:
    for entry in entries:
        if entry.get("implementation") == implementation:
            return entry
    raise ProwlarrError(f"no schema entry for {implementation}")


def set_field(entry: dict[str, Any], name: str, value: object) -> None:
    for field in entry["fields"]:
        if field["name"] == name:
            field["value"] = value
            return
    raise ProwlarrError(f"no field {name} in {entry.get('implementation')}")


def application_payload(application: Application, prowlarr_url: str) -> dict[str, Any]:
    implementation = application.implementation
    schema = schema_entry(call("GET", "/api/v1/applications/schema"), implementation)
    payload = dict(schema)
    payload["name"] = f"capture-{implementation.lower()}"
    payload["syncLevel"] = "fullSync"
    payload["fields"] = [dict(field) for field in schema["fields"]]
    set_field(payload, "prowlarrUrl", prowlarr_url)
    set_field(payload, "baseUrl", application.base_url)
    set_field(payload, "apiKey", application.api_key)
    return payload


def indexer_payload(implementation: str, name: str) -> dict[str, Any]:
    schema = schema_entry(call("GET", "/api/v1/indexer/schema"), implementation)
    payload = dict(schema)
    payload["name"] = name
    payload["fields"] = [dict(field) for field in schema["fields"]]
    torrent = implementation == "Torznab"
    set_field(payload, "baseUrl", FIXTURE_TORZNAB if torrent else FIXTURE_NEWZNAB)
    set_field(payload, "apiPath", "/torznab/api" if torrent else "/api")
    set_field(payload, "apiKey", FIXTURE_KEY)
    payload["appProfileId"] = 1
    return payload


def run_sync() -> None:
    command = call("POST", "/api/v1/command", {"name": "ApplicationIndexerSync"})
    identifier = command["id"]
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        state = call("GET", f"/api/v1/command/{identifier}")
        if state["status"] in {"completed", "failed", "aborted"}:
            print(f"  sync command {identifier}: {state['status']}", flush=True)
            return
        time.sleep(1)
    raise ProwlarrError("ApplicationIndexerSync did not finish within 120s")


def reset() -> None:
    """Leave Prowlarr with no applications or indexers before capturing."""
    for resource in ("applications", "indexer"):
        for entry in call("GET", f"/api/v1/{resource}") or []:
            _ = call("DELETE", f"/api/v1/{resource}/{entry['id']}")


def journal_length() -> int:
    if not os.path.exists(JOURNAL):
        return 0
    with open(JOURNAL, encoding="utf-8") as handle:
        return sum(1 for _ in handle)


def journal_slice(start: int) -> list[dict[str, Any]]:
    with open(JOURNAL, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle.read().splitlines()[start:]]


def settle(marker: int, quiet_seconds: float = 3.0) -> list[dict[str, Any]]:
    """Wait until the journal stops growing, then return everything new."""
    last = journal_length()
    stable_since = time.monotonic()
    while time.monotonic() - stable_since < quiet_seconds:
        time.sleep(0.5)
        current = journal_length()
        if current != last:
            last = current
            stable_since = time.monotonic()
    return journal_slice(marker)


def scenario(name: str, exchanges: list[dict[str, Any]]) -> dict[str, Any]:
    surfaces = sorted({entry["surface"] for entry in exchanges})
    print(f"  {name}: {len(exchanges)} exchanges across {surfaces or ['none']}", flush=True)
    return {"scenario": name, "surfaces": surfaces, "exchanges": exchanges}


def version_of(application: Application) -> str:
    request = urllib.request.Request(
        f"http://127.0.0.1:{application.host_port}/api/{application.api}/system/status"
    )
    request.add_header("X-Api-Key", application.api_key)
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read())
    return str(payload["version"])


def main() -> int:
    if not os.path.isdir(os.path.dirname(JOURNAL) or "."):
        print(f"journal directory missing: {JOURNAL}", file=sys.stderr)
        return 2
    status = call("GET", "/api/v1/system/status")
    print(f"prowlarr {status['version']} ({status['appName']})", flush=True)

    reset()
    scenarios: list[dict[str, Any]] = []

    print("step 1: application test (no persistence)", flush=True)
    marker = journal_length()
    for application in APPS.values():
        payload = application_payload(application, PROWLARR_INTERNAL)
        _ = call("POST", "/api/v1/applications/test", payload)
    scenarios.append(scenario("applications_test", settle(marker)))

    print("step 2: add indexers, then add the applications (fullSync)", flush=True)
    torznab = call(
        "POST",
        "/api/v1/indexer",
        indexer_payload("Torznab", "capture-torznab"),
        params="forceSave=true",
    )
    newznab = call(
        "POST",
        "/api/v1/indexer",
        indexer_payload("Newznab", "capture-newznab"),
        params="forceSave=true",
    )
    print(f"  indexers: {torznab['id']} torznab, {newznab['id']} newznab", flush=True)
    marker = journal_length()
    applications = [
        call(
            "POST",
            "/api/v1/applications",
            application_payload(application, PROWLARR_INTERNAL),
        )
        for application in APPS.values()
    ]
    scenarios.append(scenario("sync_create", settle(marker)))

    print("step 3: idempotent resync with both indexers already remote", flush=True)
    marker = journal_length()
    run_sync()
    scenarios.append(scenario("sync_resync_noop", settle(marker)))

    print("step 4: edit the Prowlarr indexer and resync", flush=True)
    marker = journal_length()
    torznab["name"] = "capture-torznab-renamed"
    torznab["priority"] = 40
    _ = call("PUT", f"/api/v1/indexer/{torznab['id']}", torznab, params="forceSave=true")
    run_sync()
    scenarios.append(scenario("sync_update", settle(marker)))

    print("step 5: delete the Newznab indexer", flush=True)
    marker = journal_length()
    _ = call("DELETE", f"/api/v1/indexer/{newznab['id']}")
    run_sync()
    scenarios.append(scenario("sync_delete", settle(marker)))

    print("step 6: force-save retry via an unvalidatable Prowlarr URL", flush=True)
    marker = journal_length()
    unvalidatable = applications[0]
    for field in unvalidatable["fields"]:
        if field["name"] == "prowlarrUrl":
            field["value"] = UNREACHABLE_PROWLARR
    _ = call(
        "PUT",
        f"/api/v1/applications/{unvalidatable['id']}",
        unvalidatable,
        params="forceSave=true",
    )
    run_sync()
    scenarios.append(scenario("force_save_retry", settle(marker)))

    os.makedirs(OUT_DIR, exist_ok=True)
    for entry in scenarios:
        path = os.path.join(OUT_DIR, f"{entry['scenario']}.json")
        with open(path, "w", encoding="utf-8") as handle:
            _ = handle.write(json.dumps(entry, indent=2) + "\n")
    manifest = {
        "captured_against": {
            "prowlarr": status["version"],
            **{name: version_of(application) for name, application in APPS.items()},
        },
        "scenarios": [
            {
                "scenario": entry["scenario"],
                "surfaces": entry["surfaces"],
                "exchanges": len(entry["exchanges"]),
                "operations": sorted(
                    {
                        f"{item['request']['method']} {item['request']['path']}"
                        for item in entry["exchanges"]
                    }
                ),
            }
            for entry in scenarios
        ],
    }
    with open(os.path.join(OUT_DIR, "manifest.json"), "w", encoding="utf-8") as handle:
        _ = handle.write(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {len(scenarios)} scenario fixtures to {OUT_DIR}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
