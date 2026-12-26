"""Idempotently configure the persistent local development lab.

Run this inside the Solarr container as ``python /lab/bootstrap.py``.  The
script creates only lab records that are absent; a later run does not rewrite
an operator's edits to an existing record.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Mapping
from typing import Any, cast
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

SOLARR_URL = os.environ.get("SOLARR_URL", "http://127.0.0.1:8989").rstrip("/")
SOLARR_INTERNAL_URL = os.environ.get("SOLARR_INTERNAL_URL", "http://solarr:8989").rstrip("/")
SOLARR_API_KEY = os.environ.get("SOLARR_API_KEY", "lab-key")
PROWLARR_URL = os.environ.get("PROWLARR_URL", "http://prowlarr:9696").rstrip("/")
PROWLARR_API_KEY = os.environ.get("PROWLARR_API_KEY", "a" * 32)
PROWLARR_INTERNAL_URL = os.environ.get("PROWLARR_INTERNAL_URL", PROWLARR_URL).rstrip("/")
FIXTURE_API_KEY = os.environ.get("FIXTURE_API_KEY", "fixture-key")
FIXTURE_URL = os.environ.get("FIXTURE_URL", "http://fixture:9080").rstrip("/")
FIXTURE_TLS_URL = os.environ.get("FIXTURE_TLS_URL", "https://fixture:9443").rstrip("/")
TORZNAB_URL = os.environ.get("FIXTURE_TORZNAB_URL", f"{FIXTURE_URL}/torznab").rstrip("/")
NEWZNAB_URL = os.environ.get("FIXTURE_NEWZNAB_URL", "http://usenet:9081/newznab").rstrip("/")
TMDB_TOKEN = os.environ.get("FIXTURE_TMDB_TOKEN", "fixture-tmdb-token")
TVDB_API_KEY = os.environ.get("FIXTURE_TVDB_API_KEY", "fixture-tvdb-key")
SAB_API_KEY = os.environ.get("SAB_API_KEY", "d05a1e2f3c4b5a69788796a5b4c3d2e1")
LIBRARY_ROOT = os.environ.get("LAB_LIBRARY_ROOT", "/data/library")

MOVIE_PROFILE = "lab-movie"
SERIES_PROFILE = "lab-series-web"
ROOT_FOLDER_NAME = "lab-library"


class LabFailure(RuntimeError):
    """A lab dependency or assertion failed."""


class HttpClient:
    def __init__(self, base_url: str, api_key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def request(self, method: str, path: str, body: object | None = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        request = Request(
            f"{self.base_url}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json", "X-Api-Key": self.api_key},
        )
        try:
            with urlopen(request, timeout=120) as response:
                payload = response.read()
        except HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            raise LabFailure(f"{method} {path} -> {error.code}: {detail[:1000]}") from None
        return json.loads(payload) if payload else None

    def query(self, path: str, parameters: Mapping[str, object]) -> Any:
        return self.request("GET", f"{path}?{urlencode(parameters)}")


SOLARR = HttpClient(SOLARR_URL, SOLARR_API_KEY)
PROWLARR = HttpClient(PROWLARR_URL, PROWLARR_API_KEY)


def wait_for(
    label: str,
    check: Callable[[], Any],
    *,
    timeout: float = 180,
    interval: float = 2,
) -> Any:
    deadline = time.monotonic() + timeout
    last = "no attempt made"
    while time.monotonic() < deadline:
        try:
            value = check()
            if value is not None:
                return value
            last = "check returned no result"
        except (LabFailure, URLError, OSError) as error:
            last = str(error)
        time.sleep(interval)
    raise LabFailure(f"timed out waiting for {label}: {last}")


def require(condition: object, message: str) -> None:
    if not condition:
        raise LabFailure(message)


def objects(value: Any, label: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise LabFailure(f"{label} did not return a list of objects")
    result: list[dict[str, Any]] = []
    for item in cast(list[object], value):
        if not isinstance(item, dict):
            raise LabFailure(f"{label} did not return a list of objects")
        result.append(cast(dict[str, Any], item))
    return result


def _by_key(path: str, key: str) -> dict[str, Any] | None:
    for item in objects(SOLARR.request("GET", f"/api/v1/{path}"), path):
        if item.get("key") == key:
            return item
    return None


def _ensure_native(path: str, body: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    existing = _by_key(path, str(body["key"]))
    if existing is not None:
        return existing, False
    created = SOLARR.request("POST", f"/api/v1/{path}", body)
    if not isinstance(created, dict):
        raise LabFailure(f"creating {path}/{body['key']} returned no object")
    return cast(dict[str, Any], created), True


def _probe(path: str, plugin_id: str, configuration: dict[str, str]) -> dict[str, Any] | None:
    result = SOLARR.request(
        "POST",
        f"/api/v1/{path}/test",
        {"plugin_id": plugin_id, "configuration": configuration},
    )
    if not isinstance(result, dict):
        return None
    typed = cast(dict[str, Any], result)
    if not typed.get("ok"):
        return None
    return typed


def provision_native() -> dict[str, Any]:
    created: list[str] = []
    probes: dict[str, Any] = {}

    folders = objects(SOLARR.request("GET", "/api/v1/root-folders"), "root-folders")
    if not any(folder.get("path") == LIBRARY_ROOT for folder in folders):
        SOLARR.request(
            "POST", "/api/v1/root-folders", {"path": LIBRARY_ROOT, "name": ROOT_FOLDER_NAME}
        )
        created.append(f"root-folders/{LIBRARY_ROOT}")

    profiles = (
        {
            "key": MOVIE_PROFILE,
            "name": "Lab movie (HD through Bluray)",
            "groups": [["hdtv-720p"], ["webdl-1080p"], ["bluray-1080p"]],
            "cutoff": "bluray-1080p",
        },
        {
            "key": SERIES_PROFILE,
            "name": "Lab series (Web only)",
            "groups": [["hdtv-720p"], ["webdl-1080p"]],
            "cutoff": "webdl-1080p",
        },
    )
    for body in profiles:
        _, added = _ensure_native("quality-profiles", body)
        if added:
            created.append(f"quality-profiles/{body['key']}")

    instances: tuple[tuple[str, str, str, str, dict[str, str]], ...] = (
        (
            "metadata-providers",
            "lab-tmdb",
            "Lab TMDB",
            "org.solarr.tmdb",
            {
                "api_token": TMDB_TOKEN,
                "base_url": f"{FIXTURE_URL}/tmdb/3",
                "image_base_url": f"{FIXTURE_TLS_URL}/images",
                "timeout": "10",
            },
        ),
        (
            "metadata-providers",
            "lab-tvdb",
            "Lab TVDB",
            "org.solarr.tvdb",
            {"api_key": TVDB_API_KEY, "base_url": f"{FIXTURE_URL}/tvdb/v4", "timeout": "10"},
        ),
        (
            "download-clients",
            "lab-qbt",
            "Lab qBittorrent",
            "org.solarr.qbittorrent",
            {
                "url": "http://qbittorrent:8080",
                "username": "admin",
                "password": "solarr-tracer",
            },
        ),
        (
            "download-clients",
            "lab-sab",
            "Lab SABnzbd",
            "org.solarr.sabnzbd",
            {"url": "http://sabnzbd:8080", "api_key": SAB_API_KEY},
        ),
    )
    if _by_key("metadata-providers", "lab-tmdb") is None:
        # A new host starts with default sources (ADR-0083), which would answer
        # before the lab's fixtures and reach the internet. Once the lab is set
        # up, a source of that name is the developer's own.
        for key in ("tmdb", "tvdb", "tvmaze"):
            if _by_key("metadata-providers", key) is not None:
                SOLARR.request("DELETE", f"/api/v1/metadata-providers/{key}")
    for path, key, name, plugin_id, configuration in instances:
        if _by_key(path, key) is not None:
            continue
        probes[key] = wait_for(
            f"{name} probe", lambda p=path, i=plugin_id, c=configuration: _probe(p, i, c)
        )
        _, added = _ensure_native(
            path,
            {
                "key": key,
                "name": name,
                "plugin_id": plugin_id,
                "configuration": configuration,
            },
        )
        if added:
            created.append(f"{path}/{key}")
    return {"created": created, "probes": probes}


def _schema(entries: Any, implementation: str, label: str) -> dict[str, Any]:
    for entry in objects(entries, label):
        if entry.get("implementation") == implementation:
            return entry
    raise LabFailure(f"Prowlarr has no {label} schema for {implementation}")


def _set_field(payload: dict[str, Any], name: str, value: object) -> None:
    fields = payload.get("fields")
    if not isinstance(fields, list):
        raise LabFailure(f"Prowlarr schema {payload.get('implementation')} has no fields")
    for raw in cast(list[object], fields):
        if isinstance(raw, dict):
            field = cast(dict[str, Any], raw)
            if field.get("name") == name:
                field["value"] = value
                return
    raise LabFailure(f"Prowlarr schema {payload.get('implementation')} has no field {name}")


def field_value(payload: Mapping[str, Any], name: str) -> object | None:
    fields = payload.get("fields")
    if isinstance(fields, list):
        for raw in cast(list[object], fields):
            if isinstance(raw, dict):
                field = cast(dict[str, Any], raw)
                if field.get("name") == name:
                    return field.get("value")
    return None


def _copy_schema(schema: dict[str, Any]) -> dict[str, Any]:
    payload = dict(schema)
    fields = schema.get("fields")
    if not isinstance(fields, list):
        raise LabFailure("Prowlarr schema omitted fields")
    copied: list[object] = []
    for field in cast(list[object], fields):
        copied.append(dict(cast(dict[str, Any], field)) if isinstance(field, dict) else field)
    payload["fields"] = copied
    return payload


def _indexer_payload(schema: dict[str, Any], name: str, endpoint: str) -> dict[str, Any]:
    payload = _copy_schema(schema)
    payload["name"] = name
    _set_field(payload, "baseUrl", endpoint)
    _set_field(payload, "apiPath", "/api")
    _set_field(payload, "apiKey", FIXTURE_API_KEY)
    payload["appProfileId"] = 1
    return payload


def _application_payload(schema: dict[str, Any], surface: str) -> dict[str, Any]:
    payload = _copy_schema(schema)
    payload["name"] = f"solarr-lab-{surface}"
    payload["syncLevel"] = "fullSync"
    _set_field(payload, "prowlarrUrl", PROWLARR_INTERNAL_URL)
    _set_field(payload, "baseUrl", f"{SOLARR_INTERNAL_URL}/{surface}")
    _set_field(payload, "apiKey", SOLARR_API_KEY)
    return payload


def _wait_prowlarr_idle() -> None:
    def idle() -> bool | None:
        commands = objects(PROWLARR.request("GET", "/api/v1/command"), "Prowlarr commands")
        pending = [item for item in commands if item.get("status") in {"queued", "started"}]
        return True if not pending else None

    wait_for("Prowlarr command queue", idle)


def _run_prowlarr_sync() -> dict[str, Any]:
    command = PROWLARR.request("POST", "/api/v1/command", {"name": "ApplicationIndexerSync"})
    if not isinstance(command, dict):
        raise LabFailure("sync returned no object")
    typed_command = cast(dict[str, Any], command)
    if typed_command.get("id") is None:
        raise LabFailure("sync returned no id")
    command_id = quote(str(typed_command["id"]), safe="")

    def completed() -> dict[str, Any] | None:
        state = PROWLARR.request("GET", f"/api/v1/command/{command_id}")
        if not isinstance(state, dict):
            return None
        typed_state = cast(dict[str, Any], state)
        status = typed_state.get("status")
        if status in {"failed", "aborted"}:
            raise LabFailure(f"Prowlarr sync ended {status}: {typed_state.get('message', '')}")
        return typed_state if status == "completed" else None

    return wait_for("Prowlarr application sync", completed)


def provision_prowlarr() -> dict[str, Any]:
    wait_for("Prowlarr", lambda: PROWLARR.request("GET", "/api/v1/health"))
    indexer_schemas = PROWLARR.request("GET", "/api/v1/indexer/schema")
    application_schemas = PROWLARR.request("GET", "/api/v1/applications/schema")
    created: list[str] = []

    existing_indexers = objects(PROWLARR.request("GET", "/api/v1/indexer"), "Prowlarr indexers")
    for implementation, name, endpoint in (
        ("Torznab", "solarr-lab-torrents", TORZNAB_URL),
        ("Newznab", "solarr-lab-usenet", NEWZNAB_URL),
    ):
        matching = next(
            (
                item
                for item in existing_indexers
                if item.get("name") == name
                or (
                    item.get("implementation") == implementation
                    and field_value(item, "baseUrl") == endpoint
                    and field_value(item, "apiPath") == "/api"
                )
            ),
            None,
        )
        if matching is not None:
            continue
        body = _indexer_payload(_schema(indexer_schemas, implementation, "indexer"), name, endpoint)
        PROWLARR.request("POST", "/api/v1/indexer/test", body)
        PROWLARR.request("POST", "/api/v1/indexer", body)
        created.append(f"indexer/{name}")

    existing_apps = objects(
        PROWLARR.request("GET", "/api/v1/applications"), "Prowlarr applications"
    )
    for implementation, surface in (("Sonarr", "sonarr"), ("Radarr", "radarr")):
        name = f"solarr-lab-{surface}"
        base_url = f"{SOLARR_INTERNAL_URL}/{surface}"
        matching = next(
            (
                item
                for item in existing_apps
                if item.get("name") == name
                or (
                    item.get("implementation") == implementation
                    and field_value(item, "baseUrl") == base_url
                )
            ),
            None,
        )
        if matching is not None:
            continue
        body = _application_payload(
            _schema(application_schemas, implementation, "application"), surface
        )
        PROWLARR.request("POST", "/api/v1/applications/test", body)
        PROWLARR.request("POST", "/api/v1/applications", body)
        created.append(f"applications/{name}")

    _wait_prowlarr_idle()
    sync = _run_prowlarr_sync()
    _wait_prowlarr_idle()
    return {"created": created, "sync": {"id": sync.get("id"), "status": sync.get("status")}}


def seed_library() -> dict[str, Any]:
    searches: dict[str, Any] = {}
    for label, query, kind, identifier in (
        ("movie", "Blade Runner", "movie", "78"),
        ("series", "Show Name", "series", "5001"),
    ):
        answer = SOLARR.query("/api/v1/metadata/search", {"query": query, "kind": kind})
        require(isinstance(answer, dict), f"metadata search for {query} returned no object")
        candidates = objects(answer.get("candidates"), f"metadata candidates for {query}")
        require(
            any(str(candidate.get("id")) == identifier for candidate in candidates),
            f"metadata search for {query} did not return {identifier}",
        )
        searches[label] = len(candidates)

    movie = SOLARR.request(
        "POST",
        "/api/v1/library",
        {
            "kind": "movie",
            "namespace": "tmdb",
            "id": "78",
            "root_folder": LIBRARY_ROOT,
            "profile": MOVIE_PROFILE,
        },
    )
    series = SOLARR.request(
        "POST",
        "/api/v1/library",
        {
            "kind": "series",
            "namespace": "tvdb",
            "id": "5001",
            "root_folder": LIBRARY_ROOT,
            "profile": SERIES_PROFILE,
        },
    )
    require(isinstance(movie, dict) and isinstance(series, dict), "library seed returned no object")
    return {"movie": movie, "series": series, "searches": searches}


def main() -> int:
    wait_for("Solarr", lambda: SOLARR.request("GET", "/api/v1/health"), timeout=120)
    native = provision_native()
    prowlarr = provision_prowlarr()
    library = seed_library()
    evidence = {"native": native, "prowlarr": prowlarr, "library": library}
    print(json.dumps(evidence, indent=2, sort_keys=True))
    print("lab bootstrap: PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (LabFailure, URLError, OSError) as error:
        print(f"lab bootstrap: FAIL — {error}", file=sys.stderr)
        raise SystemExit(1) from None
