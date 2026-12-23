"""Run each ecosystem tool's own connection test against Solarr.

Phase 2 slice 2.2's acceptance. Nothing here asserts what Solarr answered by
reading Solarr — the point is that Overseerr, Bazarr, and Recyclarr, unmodified,
consider Solarr's compatibility surfaces usable. Notifiarr cannot be driven at
all without a notifiarr.com account (slice 2.0's recorded blocker), so it is
reported as blocked rather than counted as a pass.

Evidence lands in ``runtime/out/evidence.json`` next to this file, and a summary
goes to stdout for the maintainer's status notes.

Stdlib only; no Solarr import.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from typing import Any

COMPOSE = (
    "docker",
    "compose",
    "-f",
    "docker/compat-verify/compose.yaml",
    *(
        ("-f", "docker/compat-verify/compose.host.yaml")
        if os.environ.get("VERIFY_NETWORK_MODE") == "host"
        else ()
    ),
)
RUNTIME = os.environ.get("VERIFY_RUNTIME", "docker/compat-verify/runtime")
SOLARR = f"http://127.0.0.1:{os.environ.get('SOLARR_VERIFY_PORT', '38989')}"
OVERSEERR = f"http://127.0.0.1:{os.environ.get('OVERSEERR_VERIFY_PORT', '35055')}"
BAZARR = f"http://127.0.0.1:{os.environ.get('BAZARR_VERIFY_PORT', '36767')}"

SOLARR_KEY = os.environ.get("SOLARR_API_KEY", "verify-key")
OVERSEERR_KEY = os.environ.get("OVERSEERR_API_KEY", "d" * 32)
BAZARR_KEY = os.environ.get("BAZARR_API_KEY", "e" * 32)
FIXTURE_KEY = os.environ.get("FIXTURE_API_KEY", "fixture-key")
FIXTURE_TMDB_TOKEN = os.environ.get("FIXTURE_TMDB_TOKEN", "fixture-tmdb-token")

# The title seed_library.py takes from the capture. Asserting on it rather than
# on a count is what stops a Bazarr carrying a row from an earlier run — or one
# that synced something else entirely — from passing by accident.
REQUEST_TMDB_ID = 78
REQUESTED_MOVIE = "Blade Runner"
# Under the root folder Overseerr adds through, because an import files content
# where its own target says it lives rather than under the process-level
# ``--library-root``. Overseerr's Radarr activeDirectory is /library/movies
# (prepare_settings.py), so that is the folder the movie is filed in.
IMPORTED_PATH = "/library/movies/Blade Runner (1982)/Blade Runner (1982).mkv"

# How many of the guide's custom formats the sync writes, and the profile it
# scores them on. Three is what the capture used: enough that a surface
# answering one format by luck cannot pass, few enough to stay readable.
RECYCLARR_FORMAT_COUNT = 3
SCORED_PROFILE = "Any"

# What Recyclarr prints when it cannot reach or authenticate against a server.
# This list is a backstop only: the actual pass condition is positive (Recyclarr
# read the emulated version off each surface), because a substring blacklist
# silently passes every failure phrasing nobody thought of.
CONNECTION_FAILURES = (
    "unable to connect",
    "failed to connect",
    "unable to obtain service version information",
    "problem connecting to the service",
    "name does not resolve",
    "unauthorized",
    "invalid api key",
    "connection refused",
)

# What Solarr answers on `system/status`. Recyclarr logs the version it read off
# each surface before it does anything else, so seeing both is proof the
# connection and the credential worked.
EMULATED_VERSIONS = {
    "sonarr": "4.0.19.2979",
    "radarr": "6.3.0.10514",
}


class VerifyError(RuntimeError):
    pass


def request(
    method: str,
    url: str,
    *,
    key_header: tuple[str, str] | None = None,
    payload: object | None = None,
    form: Sequence[tuple[str, str]] | None = None,
) -> tuple[int, Any]:
    if payload is not None and form is not None:
        raise ValueError("request cannot carry both JSON and form data")
    body = (
        json.dumps(payload).encode()
        if payload is not None
        else urllib.parse.urlencode(form).encode()
        if form is not None
        else None
    )
    call = urllib.request.Request(url, data=body, method=method)
    if key_header is not None:
        call.add_header(*key_header)
    if body is not None:
        call.add_header(
            "Content-Type",
            "application/json" if payload is not None else "application/x-www-form-urlencoded",
        )
    try:
        with urllib.request.urlopen(call, timeout=60) as response:
            raw = response.read()
            status = response.status
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")[:500]
    if not raw:
        return status, None
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, raw.decode("utf-8", "replace")[:500]


def compose(*arguments: str) -> tuple[int, str]:
    result = subprocess.run((*COMPOSE, *arguments), capture_output=True, text=True, check=False)
    return result.returncode, result.stdout + result.stderr


def wait_for(url: str) -> None:
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5):
                return
        except urllib.error.HTTPError:
            return
        except (urllib.error.URLError, OSError):
            time.sleep(3)
    raise VerifyError(f"{url} never answered")


def _native(method: str, path: str, payload: object | None = None) -> Any:
    status, body = request(
        method,
        f"{SOLARR}/api/v1{path}",
        key_header=("X-Api-Key", SOLARR_KEY),
        payload=payload,
    )
    if status < 200 or status >= 300:
        raise VerifyError(f"native {method} {path} answered {status}: {body!r}")
    return body


def _wait_for_value(label: str, check, timeout: float = 240, interval: float = 3) -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        last = check()
        if last is not None:
            return last
        time.sleep(interval)
    raise VerifyError(f"timed out waiting for {label}; last value: {last!r}")


def provision_live_dependencies() -> dict[str, Any]:
    """Configure the real built-ins against the controlled Docker services."""

    metadata = {
        "api_token": FIXTURE_TMDB_TOKEN,
        "base_url": "http://fixture:9080/tmdb/3",
        "image_base_url": "http://fixture:9080/images",
        "timeout": "10",
    }
    indexer = {"url": "http://fixture:9080/torznab", "api_key": FIXTURE_KEY}
    qbt = {
        "url": "http://qbittorrent:8080",
        "username": "admin",
        "password": "solarr-tracer",
    }

    def ready(path: str, plugin: str, configuration: dict[str, str]) -> Any:
        probe = _native(
            "POST", f"/{path}/test", {"plugin_id": plugin, "configuration": configuration}
        )
        return probe if isinstance(probe, dict) and probe.get("ok") else None

    probes = {
        "metadata": _wait_for_value(
            "fixture TMDB probe",
            lambda: ready("metadata-providers", "org.solarr.tmdb", metadata),
            timeout=90,
        ),
        "indexer": _wait_for_value(
            "fixture Torznab probe",
            lambda: ready("indexers", "org.solarr.torznab", indexer),
            timeout=90,
        ),
        "download_client": _wait_for_value(
            "qBittorrent probe",
            lambda: ready("download-clients", "org.solarr.qbittorrent", qbt),
            timeout=180,
        ),
    }
    # A new host starts with TMDB and TVmaze (ADR-0083), which would answer
    # before the fixture and reach the internet.
    for source in _native("GET", "/metadata-providers"):
        _native("DELETE", f"/metadata-providers/{source['key']}")
    for path, key, name, plugin, configuration in (
        ("metadata-providers", "fixture-tmdb", "Fixture TMDB", "org.solarr.tmdb", metadata),
        ("indexers", "controlled", "Controlled fixture", "org.solarr.torznab", indexer),
        ("download-clients", "qbt", "qBittorrent", "org.solarr.qbittorrent", qbt),
    ):
        _native(
            "POST",
            f"/{path}",
            {
                "key": key,
                "name": name,
                "plugin_id": plugin,
                "configuration": configuration,
            },
        )
    lookup = _compat_query("radarr", "movie/lookup", "term=tmdb%3A78")
    if len(lookup) != 1 or lookup[0].get("tmdbId") != REQUEST_TMDB_ID:
        raise VerifyError(f"fixture metadata lookup did not resolve tmdb:78: {lookup!r}")
    return {"probes": probes, "lookup": lookup[0]}


def overseerr_connection() -> dict[str, Any]:
    """Overseerr's own 'Test' button, once per surface."""

    results: dict[str, Any] = {}
    for surface in ("sonarr", "radarr"):
        status, body = request(
            "POST",
            f"{OVERSEERR}/api/v1/settings/{surface}/test",
            key_header=("X-Api-Key", OVERSEERR_KEY),
            payload={
                "hostname": "solarr",
                "port": 8989,
                "apiKey": SOLARR_KEY,
                "useSsl": False,
                "baseUrl": f"/{surface}",
                "activeDirectory": "/library",
            },
        )
        passed = status == 200 and isinstance(body, dict)
        results[surface] = {
            "status": status,
            "passed": passed,
            "profiles": len(body.get("profiles", [])) if isinstance(body, dict) else None,
            "rootFolders": len(body.get("rootFolders", [])) if isinstance(body, dict) else None,
            "detail": None if passed else body,
        }
    return results


def overseerr_library() -> dict[str, Any]:
    """Slice 2.3: Overseerr reads the library, not just the connection.

    Two positive statements, both about content. The connection test now hands
    back the root folders Solarr really has, which is 2.3's ``rootfolder`` read
    answered through Overseerr's own client; and Overseerr's scan jobs walk
    ``series``/``movie`` and record what they found as media rows. The scan is
    reported separately because it also depends on Overseerr reaching TMDB — a
    scan that found nothing while the network was down is not our failure, and
    conflating the two would make this assertion lie in both directions.
    """

    roots: dict[str, Any] = {}
    for surface, expected in (("sonarr", None), ("radarr", "/library/movies")):
        status, body = request(
            "POST",
            f"{OVERSEERR}/api/v1/settings/{surface}/test",
            key_header=("X-Api-Key", OVERSEERR_KEY),
            payload={
                "hostname": "solarr",
                "port": 8989,
                "apiKey": SOLARR_KEY,
                "useSsl": False,
                "baseUrl": f"/{surface}",
                "activeDirectory": "/library",
            },
        )
        folders = body.get("rootFolders", []) if isinstance(body, dict) else []
        paths = [folder.get("path") for folder in folders if isinstance(folder, dict)]
        roots[surface] = {
            "status": status,
            "paths": paths,
            "passed": True if expected is None else expected in paths,
            "note": (
                "not applicable in the one-movie-only pre-request state"
                if expected is None
                else None
            ),
        }

    for job in ("sonarr-scan", "radarr-scan"):
        _ = request(
            "POST",
            f"{OVERSEERR}/api/v1/settings/jobs/{job}/run",
            key_header=("X-Api-Key", OVERSEERR_KEY),
        )
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        _, jobs = request(
            "GET", f"{OVERSEERR}/api/v1/settings/jobs", key_header=("X-Api-Key", OVERSEERR_KEY)
        )
        listed = jobs if isinstance(jobs, list) else []
        if not [
            job
            for job in listed
            if isinstance(job, dict) and job.get("id", "").endswith("-scan") and job.get("running")
        ]:
            break
        time.sleep(3)

    _, media = request(
        "GET", f"{OVERSEERR}/api/v1/media?take=50", key_header=("X-Api-Key", OVERSEERR_KEY)
    )
    found = media.get("results", []) if isinstance(media, dict) else []
    return {
        "rootFolders": roots,
        "scanned_media": len(found),
        "passed": roots["radarr"]["passed"] and len(found) >= 1,
    }


def bazarr_movies() -> list[str]:
    _, body = request("GET", f"{BAZARR}/api/movies", key_header=("X-API-KEY", BAZARR_KEY))
    rows = body.get("data", []) if isinstance(body, dict) else []
    return [str(row.get("title")) for row in rows if isinstance(row, dict) and row.get("title")]


def configure_bazarr_english_profile() -> dict[str, Any]:
    """Create one English profile through stock Bazarr's settings API."""

    profile = {
        "profileId": 1,
        "name": "English",
        "cutoff": 1,
        "items": [
            {
                "id": 1,
                "language": "en",
                "audio_exclude": "False",
                "audio_only_include": "False",
                "forced": "False",
                "hi": "False",
            }
        ],
        "mustContain": [],
        "mustNotContain": [],
        "originalFormat": False,
        "tag": None,
    }
    status, body = request(
        "POST",
        f"{BAZARR}/api/system/settings",
        key_header=("X-API-KEY", BAZARR_KEY),
        form=(
            ("languages-enabled", "en"),
            ("languages-profiles", json.dumps([profile], separators=(",", ":"))),
            ("settings-general-movie_default_profile", "1"),
            ("settings-general-use_embedded_subs", "false"),
        ),
    )
    if status != 204:
        raise VerifyError(f"Bazarr English profile setup answered {status}: {body!r}")
    status, profiles = request(
        "GET",
        f"{BAZARR}/api/system/languages/profiles",
        key_header=("X-API-KEY", BAZARR_KEY),
    )
    if status != 200 or not isinstance(profiles, list) or not profiles:
        raise VerifyError(f"Bazarr did not store its English profile: {status} {profiles!r}")
    return profiles[0]


def bazarr_signalr_ready() -> dict[str, Any] | None:
    """Positive stock-client evidence that Bazarr negotiated the Radarr feed."""

    _, logs = compose("logs", "--tail", "400", "bazarr", "solarr")
    lines = logs.splitlines()
    signalr_lines = [line for line in lines if "signalr" in line.lower()]
    negotiated = any("/radarr/signalr/messages/negotiate" in line.lower() for line in lines)
    websocket = any(
        "/radarr/signalr/messages" in line.lower()
        and ("[accepted]" in line.lower() or '"websocket ' in line.lower())
        for line in lines
    )
    bazarr_connected = any(
        "signalr" in line.lower()
        and ("connected" in line.lower() or "connection established" in line.lower())
        for line in lines
    )
    if not (negotiated and (websocket or bazarr_connected)):
        return None
    return {
        "negotiate_seen": negotiated,
        "websocket_seen": websocket,
        "bazarr_connected": bazarr_connected,
        "log_tail": "\n".join(signalr_lines)[-2000:],
    }


def overseerr_add_import() -> dict[str, Any]:
    """Drive stock Overseerr and follow its search through native import."""

    before = _compat("radarr", "movie")
    if any(movie.get("tmdbId") == REQUEST_TMDB_ID for movie in before):
        raise VerifyError("tmdb:78 was already present before Overseerr's request")
    signalr = _wait_for_value("Bazarr Radarr SignalR connection", bazarr_signalr_ready, timeout=180)
    bazarr_before = bazarr_movies()
    bazarr_profile = configure_bazarr_english_profile()

    detail_status, detail = request(
        "GET",
        f"{OVERSEERR}/api/v1/movie/{REQUEST_TMDB_ID}",
        key_header=("X-Api-Key", OVERSEERR_KEY),
    )
    if detail_status != 200:
        raise VerifyError(f"Overseerr could not resolve tmdb:{REQUEST_TMDB_ID}: {detail!r}")
    status, created = request(
        "POST",
        f"{OVERSEERR}/api/v1/request",
        key_header=("X-Api-Key", OVERSEERR_KEY),
        payload={"mediaType": "movie", "mediaId": REQUEST_TMDB_ID},
    )
    if status not in (200, 201) or not isinstance(created, dict):
        raise VerifyError(f"Overseerr request answered {status}: {created!r}")

    def acquisition() -> Any:
        records = _native("GET", "/acquisitions")
        matches = [row for row in records if isinstance(row, dict)]
        return matches[-1] if matches else None

    queued = _wait_for_value("Overseerr-triggered durable acquisition", acquisition, timeout=180)
    acquisition_id = str(queued["id"])
    compat_queue = _compat_page("radarr", "queue")
    if not any(str(row.get("id")) == acquisition_id for row in compat_queue):
        # The queue lists only live downloads: one that already
        # imported is history, so its absence is only an omission while it is
        # still grabbed.
        current = _native("GET", f"/acquisitions/{acquisition_id}")
        if current.get("state") != "imported":
            raise VerifyError(
                f"compat queue omitted live acquisition {acquisition_id}: {compat_queue!r}"
            )

    def import_ready() -> Any:
        imported = _native("POST", f"/acquisitions/{acquisition_id}/import")
        if imported.get("state") == "failed":
            raise VerifyError(f"native import failed: {imported!r}")
        return imported if imported.get("state") == "imported" else None

    imported = _wait_for_value(
        "qBittorrent completion and native import", import_ready, timeout=240
    )
    if imported.get("files") != [IMPORTED_PATH]:
        raise VerifyError(f"native import used unexpected files: {imported!r}")
    native_history = _native("GET", f"/acquisitions/{acquisition_id}/history")
    compat_history = _compat_page("radarr", "history")
    matching_history = [
        row
        for row in compat_history
        if isinstance(row.get("data"), dict)
        and str(row["data"].get("acquisitionId")) == acquisition_id
    ]
    if {row.get("eventType") for row in matching_history} != {"grabbed", "imported"}:
        raise VerifyError(
            f"compat history omitted acquisition {acquisition_id}: {compat_history!r}"
        )

    def imported_movies() -> list[str] | None:
        movies = bazarr_movies()
        _, logs = compose("logs", "--tail", "80", "solarr")
        if any(
            '"GET /radarr/api/v3/movie/' in line and ' HTTP/1.1" 404' in line
            for line in logs.splitlines()
        ):
            raise VerifyError(
                "Bazarr received the SignalR import event but its movie-by-id refresh answered 404"
            )
        return movies if REQUESTED_MOVIE in movies else None

    movies_after = _wait_for_value(
        "Bazarr to ingest the imported movie from SignalR",
        imported_movies,
        timeout=240,
        interval=5,
    )
    movie_rows_status, movie_rows = request(
        "GET", f"{BAZARR}/api/movies", key_header=("X-API-KEY", BAZARR_KEY)
    )
    rows = (
        movie_rows.get("data", [])
        if movie_rows_status == 200 and isinstance(movie_rows, dict)
        else []
    )
    blade_runner = next(
        (row for row in rows if isinstance(row, dict) and row.get("title") == REQUESTED_MOVIE),
        None,
    )
    if blade_runner is None:
        raise VerifyError(f"Bazarr lost the imported movie before subtitle search: {movie_rows!r}")
    if blade_runner.get("profileId") != 1:
        raise VerifyError(
            "Bazarr did not apply its pre-import English default profile from the "
            f"SignalR event: {blade_runner!r}"
        )
    subtitle_path = IMPORTED_PATH.removesuffix(".mkv") + ".en.srt"

    def extracted_subtitle() -> str | None:
        host_path = os.path.join(RUNTIME, "media", subtitle_path.removeprefix("/library/"))
        try:
            with open(host_path, encoding="utf-8") as handle:
                content = handle.read()
        except FileNotFoundError:
            return None
        return content if "The controlled embedded English subtitle." in content else None

    subtitle = _wait_for_value(
        "Bazarr embeddedsubtitles sidecar artifact", extracted_subtitle, timeout=180, interval=3
    )
    return {
        "passed": True,
        "overseerr_detail_title": detail.get("title") if isinstance(detail, dict) else None,
        "overseerr_request": created,
        "signalr": signalr,
        "bazarr_before": bazarr_before,
        "bazarr_after": movies_after,
        "bazarr_profile": bazarr_profile,
        "subtitle": {"path": subtitle_path, "content": subtitle.strip()},
        "queue": compat_queue,
        "history": compat_history,
        "native_history": native_history,
        "imported": imported,
    }


def bazarr_connection() -> dict[str, Any]:
    """Bazarr reports the version of every *arr it can reach; that is its test."""

    status, body = request(
        "GET", f"{BAZARR}/api/system/status", key_header=("X-API-KEY", BAZARR_KEY)
    )
    data = body.get("data", {}) if isinstance(body, dict) else {}
    return {
        "status": status,
        "sonarr_version": data.get("sonarr_version"),
        "radarr_version": data.get("radarr_version"),
        "passed": bool(data.get("sonarr_version")) and bool(data.get("radarr_version")),
    }


def recyclarr_format_ids() -> list[str]:
    """Trash ids Recyclarr itself resolves, the way the capture chose them.

    `recyclarr list custom-formats sonarr` prints the guide's own ids, so the
    config below names formats that exist today rather than three ids copied out
    of a capture that a guide update could retire.
    """

    code, listing = compose(
        "run", "--rm", "--no-deps", "recyclarr", "list", "custom-formats", "sonarr"
    )
    ids = [
        line.split("#")[0].strip().removeprefix("- ").strip()
        for line in listing.splitlines()
        if line.strip().startswith("- ") and "#" in line
    ]
    if len(ids) < RECYCLARR_FORMAT_COUNT:
        raise VerifyError(f"recyclarr listed no custom formats to sync (exit {code}):\n{listing}")
    return ids[:RECYCLARR_FORMAT_COUNT]


def recyclarr_sync() -> dict[str, Any]:
    """Recyclarr's full sync: quality definitions, custom formats, and scores.

    Slice 2.2 could only ask whether Recyclarr connected, because everything it
    goes on to write was owed to a later slice. Slice 2.5 owns those surfaces, so
    the sync itself is the assertion — and its exit code is now part of the pass
    condition rather than a recorded curiosity.

    Recyclarr exiting zero says it was satisfied with our answers; it does not
    say the writes landed, because a server that accepted every write and stored
    none would look identical from outside. So the check reads Solarr back
    afterwards, over the same compatibility surfaces, and requires the sync to
    show up there: the formats created, their scores on the profile Recyclarr
    assigned them to, and quality definition sizes that changed from the ones it
    read (ADR-0028 Decisions 4 and 5).
    """

    before = _definition_sizes()
    trash_ids = recyclarr_format_ids()
    formats = "\n".join(f"          - {identifier}" for identifier in trash_ids)
    # Scores are assigned to "Any" because that is the profile the seed stores
    # under the default key and the one the capture's own sync targeted. A
    # profile Solarr does not have would make Recyclarr try to create one, which
    # upstream does with a POST nothing in the capture ever sent.
    config = f"""# Generated by docker/compat-verify/verify.py.
sonarr:
  verify-sonarr:
    base_url: http://solarr:8989/sonarr
    api_key: {SOLARR_KEY}
    quality_definition:
      type: series
    custom_formats:
      - trash_ids:
{formats}
        assign_scores_to:
          - name: {SCORED_PROFILE}

radarr:
  verify-radarr:
    base_url: http://solarr:8989/radarr
    api_key: {SOLARR_KEY}
    quality_definition:
      type: movie
"""
    path = os.path.join(RUNTIME, "recyclarr", "recyclarr.yml")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        _ = handle.write(config)
    code, output = compose("run", "--rm", "recyclarr", "sync", "--debug")
    lowered = output.lower()
    refused = [marker for marker in CONNECTION_FAILURES if marker in lowered]
    # `--debug` makes Recyclarr log `Sonarr Version: x` / `Radarr Version: y`
    # after its own version check succeeds. Requiring both is the positive half
    # of the connection test; the marker scan only adds detail when it fails.
    read_versions = {
        surface: f"{surface.capitalize()} Version: {version}" in output
        for surface, version in EMULATED_VERSIONS.items()
    }
    connected = all(read_versions.values()) and not refused

    created = _compat("sonarr", "customformat")
    named = sorted(str(row.get("name")) for row in created)
    scored = _scored_formats(SCORED_PROFILE)
    after = _definition_sizes()
    resized = sorted(surface for surface, sizes in after.items() if sizes != before.get(surface))
    return {
        "connection": {
            "passed": connected,
            "versions_read": read_versions,
            "connection_failures": refused,
        },
        "sync": {
            "passed": (
                connected
                and code == 0
                and len(created) >= len(trash_ids)
                and len(scored) >= 1
                and sorted(after) == resized
            ),
            "exit_code": code,
            "trash_ids": trash_ids,
            "formats_created": named,
            "scored_formats": scored,
            "definitions_resized": resized,
        },
        "output_tail": "\n".join(output.strip().splitlines()[-12:]),
    }


def _compat(surface: str, resource: str) -> list[dict[str, Any]]:
    return _compat_query(surface, resource, "")


def _compat_query(surface: str, resource: str, query: str) -> list[dict[str, Any]]:
    suffix = f"?{query}" if query else ""
    status, body = request(
        "GET",
        f"{SOLARR}/{surface}/api/v3/{resource}{suffix}",
        key_header=("X-Api-Key", SOLARR_KEY),
    )
    if status != 200 or not isinstance(body, list):
        raise VerifyError(f"{surface} {resource} answered {status}: {body!r}")
    return [row for row in body if isinstance(row, dict)]


def _compat_page(surface: str, resource: str) -> list[dict[str, Any]]:
    status, body = request(
        "GET",
        f"{SOLARR}/{surface}/api/v3/{resource}?page=1&pageSize=100",
        key_header=("X-Api-Key", SOLARR_KEY),
    )
    records = body.get("records") if isinstance(body, dict) else None
    if status != 200 or not isinstance(records, list):
        raise VerifyError(f"{surface} {resource} answered {status}: {body!r}")
    return [row for row in records if isinstance(row, dict)]


def _definition_sizes() -> dict[str, Any]:
    """Every surface's quality definition sizes, as the surface answers them."""

    return {
        surface: [
            {key: row.get(key) for key in ("id", "minSize", "maxSize", "preferredSize")}
            for row in _compat(surface, "qualitydefinition")
        ]
        for surface in EMULATED_VERSIONS
    }


def _scored_formats(profile_name: str) -> list[dict[str, Any]]:
    """The non-zero format scores one named profile carries on the Sonarr surface."""

    for profile in _compat("sonarr", "qualityprofile"):
        if profile.get("name") != profile_name:
            continue
        return [
            {"name": entry.get("name"), "score": entry.get("score")}
            for entry in profile.get("formatItems") or []
            if isinstance(entry, dict) and entry.get("score")
        ]
    raise VerifyError(f"the sonarr surface answers no profile named {profile_name!r}")


def notifiarr_state() -> dict[str, Any]:
    _, logs = compose("logs", "--tail", "80", "notifiarr")
    return {
        "passed": False,
        "blocked": (
            "the client only contacts an *arr when notifiarr.com instructs it to, which needs a "
            "real account API key (slice 2.0 blocker); with a placeholder it issues no request"
        ),
        "configured": logs.count("Sonarr Config") + logs.count("Radarr Config"),
    }


def main() -> int:
    print("waiting for solarr, overseerr, and bazarr", flush=True)
    wait_for(f"{SOLARR}/api/v1/health")
    wait_for(f"{OVERSEERR}/")
    wait_for(f"{BAZARR}/")

    evidence: dict[str, Any] = {
        "solarr": {
            "native_health": request(
                "GET", f"{SOLARR}/api/v1/health", key_header=("X-Api-Key", SOLARR_KEY)
            )[0]
        },
        "overseerr": overseerr_connection(),
        "bazarr": bazarr_connection(),
        "recyclarr": recyclarr_sync(),
        "notifiarr": notifiarr_state(),
        "overseerr_library": overseerr_library(),
        "live_dependencies": provision_live_dependencies(),
        "overseerr_add_import": overseerr_add_import(),
    }
    out = os.path.join(RUNTIME, "out")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "evidence.json"), "w", encoding="utf-8") as handle:
        _ = handle.write(json.dumps(evidence, indent=2) + "\n")

    print("\n=== connection tests against Solarr ===", flush=True)
    overseerr = evidence["overseerr"]
    for surface, result in overseerr.items():
        verdict = "PASS" if result["passed"] else "FAIL"
        print(
            f"  overseerr/{surface}: {verdict} (HTTP {result['status']}, "
            f"{result['profiles']} profiles, {result['rootFolders']} root folders)"
        )
    bazarr = evidence["bazarr"]
    print(
        f"  bazarr: {'PASS' if bazarr['passed'] else 'FAIL'} "
        f"(sonarr {bazarr['sonarr_version']}, radarr {bazarr['radarr_version']})"
    )
    recyclarr = evidence["recyclarr"]["connection"]
    recyclarr_writes = evidence["recyclarr"]["sync"]
    print(
        f"  recyclarr: {'PASS' if recyclarr['passed'] else 'FAIL'} "
        f"(versions read: {sorted(s for s, seen in recyclarr['versions_read'].items() if seen)}, "
        f"connection failures: {recyclarr['connection_failures'] or 'none'})"
    )
    print(f"  notifiarr: BLOCKED ({evidence['notifiarr']['blocked']})")

    print("\n=== recyclarr full sync (slice 2.5) ===", flush=True)
    print(
        f"  recyclarr sync: {'PASS' if recyclarr_writes['passed'] else 'FAIL'} "
        f"(exit {recyclarr_writes['exit_code']}, "
        f"formats created: {recyclarr_writes['formats_created']}, "
        f"scores on {SCORED_PROFILE}: {recyclarr_writes['scored_formats']}, "
        f"definitions resized: {recyclarr_writes['definitions_resized']})"
    )

    print("\n=== library reads (slice 2.3) ===", flush=True)
    overseerr_reads = evidence["overseerr_library"]
    for surface, result in overseerr_reads["rootFolders"].items():
        verdict = "N/A" if result["note"] is not None else ("PASS" if result["passed"] else "FAIL")
        print(
            f"  overseerr/{surface} root folders: "
            f"{verdict} ({result['paths']}{'; ' + result['note'] if result['note'] else ''})"
        )
    print(f"  overseerr scanned media rows: {overseerr_reads['scanned_media']}")
    live = evidence["overseerr_add_import"]
    print("\n=== live write, acquisition, import, and event flow (slices 2.4 + 2.6) ===")
    print(
        f"  overseerr -> qBittorrent -> import -> Bazarr: "
        f"{'PASS' if live['passed'] else 'FAIL'} "
        f"({live['overseerr_detail_title']!r}, {live['imported']['files']}, "
        f"Bazarr movies {live['bazarr_after']}, subtitle {live['subtitle']['path']})"
    )

    failed = [
        name
        for name, result in (
            ("overseerr/sonarr", overseerr["sonarr"]),
            ("overseerr/radarr", overseerr["radarr"]),
            ("bazarr", bazarr),
            ("recyclarr", recyclarr),
            ("recyclarr sync", recyclarr_writes),
            ("overseerr library", overseerr_reads),
            ("overseerr add/import", live),
        )
        if not result["passed"]
    ]
    if failed:
        print(f"\nfailed: {', '.join(failed)}", file=sys.stderr)
        return 1
    print("\nevery drivable tool's connection test passed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
