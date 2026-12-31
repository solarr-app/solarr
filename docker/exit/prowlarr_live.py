"""Phase 1D exit dossier: a real Prowlarr syncing into Solarr (ADR-0022 D7).

The captures characterized the Sonarr, Radarr and Readarr indexer contract from
observed traffic against the real applications. This driver closes that loop:
the same pinned Prowlarr is pointed at Solarr's own compatibility surfaces with
nothing in between, and every operation the capture recorded is exercised
against them — test, create by full sync, resync, update, and delete — with
Solarr's own answers read back through the surface Prowlarr wrote to.

Stdlib only, no Solarr import. Exit code 0 means every assertion held.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

PROWLARR = os.environ.get("PROWLARR_URL", "http://127.0.0.1:19697")
PROWLARR_KEY = os.environ.get("PROWLARR_API_KEY", "a" * 32)
PROWLARR_INTERNAL = os.environ.get("PROWLARR_INTERNAL_URL", "http://prowlarr:9696")
SOLARR = os.environ.get("SOLARR_URL", "http://127.0.0.1:8991")
SOLARR_INTERNAL = os.environ.get("SOLARR_INTERNAL_URL", "http://solarr:8989")
SOLARR_KEY = os.environ.get("SOLARR_API_KEY", "exit-key")
FIXTURE_KEY = os.environ.get("FIXTURE_API_KEY", "fixture-key")
FIXTURE_TORZNAB = os.environ.get("FIXTURE_TORZNAB_URL", "http://fixture:9080")
FIXTURE_NEWZNAB = os.environ.get("FIXTURE_NEWZNAB_URL", "http://newznab:9081")

FIXTURE_AUDIOBOOKS = os.environ.get("FIXTURE_AUDIOBOOKS_URL", "http://audiobooks:9081")

# Each surface's API version, and what Prowlarr's application for it is called.
SURFACES = {"sonarr": "v3", "radarr": "v3", "readarr": "v1"}
APPLICATIONS = {"sonarr": "Sonarr", "radarr": "Radarr", "readarr": "Readarr"}
# Prowlarr names the indexers it creates after itself, which is upstream
# behavior the surface must not tidy away.
SYNCED = " (Prowlarr)"
TORRENTS = f"fixture-torrents{SYNCED}"
RENAMED = f"fixture-torrents-renamed{SYNCED}"
USENET = f"fixture-usenet{SYNCED}"
AUDIOBOOKS = f"fixture-audiobooks{SYNCED}"
# The usenet indexer carries no audiobooks and the audiobook one no video.
EXPECTED = {
    "sonarr": {TORRENTS, USENET},
    "radarr": {TORRENTS, USENET},
    "readarr": {TORRENTS, AUDIOBOOKS},
}
# Each instance's search categories by surface: TV, anime, movies, audiobooks.
CATEGORY_FIELDS = ("tv_categories", "anime_categories", "movie_categories", "audiobook_categories")
CATEGORIES = {
    "sonarr": ("5000", "none", "none", "none"),
    "radarr": ("none", "none", "2000", "none"),
    "readarr": ("none", "none", "none", "3030"),
}


class LiveFailure(AssertionError):
    pass


def prowlarr(method: str, path: str, payload: object | None = None) -> Any:
    body = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(f"{PROWLARR}{path}", data=body, method=method)
    request.add_header("X-Api-Key", PROWLARR_KEY)
    if body is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise LiveFailure(f"{method} {path} -> {error.code}: {detail[:600]}") from None
    return json.loads(raw) if raw else None


def solarr(surface: str, path: str = "/indexer") -> Any:
    """Read one compatibility surface the way the application itself would."""

    request = urllib.request.Request(
        f"{SOLARR}/{surface}/api/{SURFACES[surface]}{path}", method="GET"
    )
    request.add_header("X-Api-Key", SOLARR_KEY)
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read()
    return json.loads(raw) if raw else None


def native(path: str) -> Any:
    request = urllib.request.Request(f"{SOLARR}/api/v1{path}", method="GET")
    request.add_header("X-Api-Key", SOLARR_KEY)
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())


def write_native(method: str, path: str, payload: object) -> Any:
    request = urllib.request.Request(
        f"{SOLARR}/api/v1{path}", data=json.dumps(payload).encode(), method=method
    )
    request.add_header("X-Api-Key", SOLARR_KEY)
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise LiveFailure(f"{method} {path} -> {error.code}: {detail[:600]}") from None


def configure(instance: dict[str, Any], **values: str) -> None:
    """Edit an indexer as Settings → Indexers does, keeping the rest."""

    write_native(
        "PUT",
        f"/indexers/{instance['key']}",
        {
            **{key: instance[key] for key in ("key", "name", "plugin_id", "config_schema_version")},
            "configuration": {
                key: value
                for key, value in {**instance["configuration"], **values}.items()
                if key != "api_key"
            },
            "retain_secret_fields": ["api_key"],
        },
    )


def require(condition: bool, message: str) -> None:
    if not condition:
        raise LiveFailure(message)


def wait_for(label: str, check, timeout: float = 180.0, interval: float = 2.0) -> Any:
    deadline = time.monotonic() + timeout
    last_error = "no attempt made"
    while time.monotonic() < deadline:
        try:
            value = check()
            if value is not None:
                return value
            last_error = "check returned no result"
        except (urllib.error.URLError, OSError, LiveFailure) as error:
            last_error = str(error)
        time.sleep(interval)
    raise LiveFailure(f"timed out waiting for {label}: {last_error}")


def schema_entry(entries: list[dict[str, Any]], implementation: str) -> dict[str, Any]:
    for entry in entries:
        if entry.get("implementation") == implementation:
            return entry
    raise LiveFailure(f"no schema entry for {implementation}")


def set_field(entry: dict[str, Any], name: str, value: object) -> None:
    for field in entry["fields"]:
        if field["name"] == name:
            field["value"] = value
            return
    raise LiveFailure(f"no field {name} in {entry.get('implementation')}")


def application_payload(implementation: str, surface: str) -> dict[str, Any]:
    schema = schema_entry(prowlarr("GET", "/api/v1/applications/schema"), implementation)
    payload = dict(schema)
    payload["name"] = f"solarr-{surface}"
    payload["syncLevel"] = "fullSync"
    payload["fields"] = [dict(field) for field in schema["fields"]]
    set_field(payload, "prowlarrUrl", PROWLARR_INTERNAL)
    set_field(payload, "baseUrl", f"{SOLARR_INTERNAL}/{surface}")
    set_field(payload, "apiKey", SOLARR_KEY)
    return payload


def indexer_payload(implementation: str, name: str, url: str) -> dict[str, Any]:
    schema = schema_entry(prowlarr("GET", "/api/v1/indexer/schema"), implementation)
    payload = dict(schema)
    payload["name"] = name
    payload["fields"] = [dict(field) for field in schema["fields"]]
    torrent = implementation == "Torznab"
    set_field(payload, "baseUrl", url)
    set_field(payload, "apiPath", "/torznab/api" if torrent else "/api")
    set_field(payload, "apiKey", FIXTURE_KEY)
    payload["appProfileId"] = 1
    return payload


def wait_idle() -> None:
    """Let Prowlarr finish the sync it starts by itself.

    Adding a fullSync application makes Prowlarr sync immediately, so a second
    sync fired on top of it races the first: the loser POSTs a name the winner
    already created, gets the 400 upstream returns, and retries with
    ``forceSave=true`` — which by upstream contract skips validation and really
    does create a second record. Waiting for the queue to drain keeps the
    dossier about the contract rather than about that race.
    """

    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        pending = [
            command
            for command in prowlarr("GET", "/api/v1/command")
            if command["status"] in {"queued", "started"}
        ]
        if not pending:
            return
        time.sleep(1)
    raise LiveFailure("Prowlarr's command queue never drained")


def run_sync() -> None:
    command = prowlarr("POST", "/api/v1/command", {"name": "ApplicationIndexerSync"})
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        state = prowlarr("GET", f"/api/v1/command/{command['id']}")
        if state["status"] in {"completed", "failed", "aborted"}:
            require(state["status"] == "completed", f"sync ended {state['status']}")
            return
        time.sleep(1)
    raise LiveFailure("ApplicationIndexerSync did not finish within 180s")


def surface_names(surface: str) -> set[str]:
    return {entry["name"] for entry in solarr(surface)}


def arrived(surface: str) -> bool | None:
    """True once the surface holds exactly the indexers Prowlarr has for it, else None.

    ``wait_for`` retries on a falsy result, so "not yet" is None rather than
    False.
    """

    return surface_names(surface) == EXPECTED[surface] or None


def main() -> int:
    wait_for("prowlarr", lambda: prowlarr("GET", "/api/v1/health"))
    wait_for("solarr", lambda: native("/health"))

    print("step 1: Prowlarr tests every application against Solarr", flush=True)
    for surface, implementation in APPLICATIONS.items():
        payload = application_payload(implementation, surface)
        # A failing test raises, so reaching the next line is the assertion.
        prowlarr("POST", "/api/v1/applications/test", payload)

    print("step 2: add the indexers, then the applications with fullSync", flush=True)
    torznab = prowlarr(
        "POST", "/api/v1/indexer", indexer_payload("Torznab", "fixture-torrents", FIXTURE_TORZNAB)
    )
    newznab, audiobooks = (
        prowlarr("POST", "/api/v1/indexer", indexer_payload("Newznab", name, url))
        for name, url in (
            ("fixture-usenet", FIXTURE_NEWZNAB),
            ("fixture-audiobooks", FIXTURE_AUDIOBOOKS),
        )
    )
    applications = [
        prowlarr("POST", "/api/v1/applications", application_payload(implementation, surface))
        for surface, implementation in APPLICATIONS.items()
    ]
    # Adding a fullSync application is itself the sync, so the assertion is
    # that Prowlarr's own sync arrives — not that a second one is needed.
    for surface in SURFACES:
        wait_for(f"{surface}: Prowlarr's indexers to arrive", lambda s=surface: arrived(s))
    wait_idle()
    instances = {entry["key"]: entry for entry in native("/indexers")}
    require(
        len(instances) == sum(len(names) for names in EXPECTED.values()),
        f"each surface's indexers should be their own instances: {sorted(instances)}",
    )
    require(
        all(entry["provenance"] for entry in instances.values()),
        f"a synced instance must record where it came from: {instances}",
    )
    for key, entry in instances.items():
        searched = tuple(entry["configuration"].get(name) for name in CATEGORY_FIELDS)
        require(
            searched == CATEGORIES[key.partition(":")[0]],
            f"{key} should search only its application's kinds: {searched}",
        )
    # What a person sets in Solarr, which every later sync has to keep.
    [torrents] = [
        entry
        for key, entry in instances.items()
        if key.startswith("readarr:") and entry["name"] == TORRENTS
    ]
    configure(torrents, timeout="45", audiobook_categories="none")

    print("step 3: an explicit resync changes nothing", flush=True)
    run_sync()
    for surface in SURFACES:
        names = surface_names(surface)
        require(names == EXPECTED[surface], f"{surface}: a resync should be a no-op, got {names}")

    print("step 4: a Prowlarr-side rename propagates", flush=True)
    torznab["name"] = "fixture-torrents-renamed"
    prowlarr("PUT", f"/api/v1/indexer/{torznab['id']}", torznab)
    wait_idle()
    run_sync()
    for surface in SURFACES:
        names = surface_names(surface)
        require(
            RENAMED in names,
            f"{surface}: the rename did not reach Solarr: {names}",
        )
    kept = native(f"/indexers/{torrents['key']}")
    require(kept["name"] == RENAMED, f"the edited instance was not updated: {kept}")
    require(
        (kept["configuration"].get("timeout"), kept["configuration"].get("audiobook_categories"))
        == ("45", "none"),
        f"the sync reset what a person set: {kept['configuration']}",
    )

    print("step 5: removing the Prowlarr indexers removes Solarr's", flush=True)
    for indexer in (newznab, audiobooks):
        prowlarr("DELETE", f"/api/v1/indexer/{indexer['id']}")
    wait_idle()
    run_sync()
    for surface in SURFACES:
        names = surface_names(surface)
        require(
            names == {RENAMED},
            f"{surface}: the deletion did not reach Solarr: {names}",
        )

    evidence = {
        "applications": [
            {"id": entry["id"], "name": entry["name"], "syncLevel": entry["syncLevel"]}
            for entry in applications
        ],
        "surfaces": {surface: solarr(surface) for surface in SURFACES},
        "native_indexers": native("/indexers"),
    }
    print(json.dumps(evidence, indent=2, sort_keys=True))
    print(
        "prowlarr: PASS — a real Prowlarr tested, created, resynced, updated, and "
        "deleted indexers through all three compatibility surfaces"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except LiveFailure as failure:
        print(f"prowlarr: FAIL — {failure}", file=sys.stderr)
        raise SystemExit(1) from None
