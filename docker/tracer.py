"""Phase 1C.3 Docker acquisition tracer (ADR-0020 / ADR-0021 Decision 5).

Runs on the host against the compose stack: provisions one movie and one
episode, a Torznab indexer instance pointing at the controlled fixture, and
a qBittorrent download-client instance — all over the authenticated native
API — then drives both acquisitions through search → decision → grab →
import → rename and asserts the decoy rejections and final library paths.

Stdlib only. Exit code 0 means every assertion held.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SOLARR_URL = os.environ.get("SOLARR_URL", "http://127.0.0.1:8989")
SOLARR_API_KEY = os.environ.get("SOLARR_API_KEY", "tracer-key")
FIXTURE_API_KEY = os.environ.get("FIXTURE_API_KEY", "fixture-key")
COMPOSE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "compose.yaml")
PAYLOAD_SIZE = 65536

MOVIE_DECOY = "Blade.Runner.1990.1080p.BluRay.x264-GRP"
MOVIE_CORRECT = "Blade.Runner.1982.1080p.BluRay.x264-GRP"
EPISODE_DECOY = "Show.Name.S05E09.1080p.BluRay.x264-GRP"
EPISODE_CORRECT = "Show.Name.S01E02.1080p.BluRay.x264-GRP"
MOVIE_PATH = "/library/Blade Runner (1982)/Blade Runner (1982).mkv"
EPISODE_PATH = "/library/Show Name/Season 01/Show Name - S01E02.mkv"


class TracerFailure(AssertionError):
    pass


def api(method: str, path: str, body: object | None = None) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    request = Request(
        f"{SOLARR_URL}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "X-Api-Key": SOLARR_API_KEY},
    )
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def wait_for(label: str, check, timeout: float = 120.0, interval: float = 2.0) -> Any:
    deadline = time.monotonic() + timeout
    last_error = "no attempt made"
    while time.monotonic() < deadline:
        try:
            value = check()
            if value is not None:
                return value
            last_error = "check returned no result"
        except (HTTPError, URLError, OSError, TracerFailure) as error:
            last_error = str(error)
        time.sleep(interval)
    raise TracerFailure(f"timed out waiting for {label}: {last_error}")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise TracerFailure(message)


def probe_ready(path: str, plugin_id: str, configuration: dict[str, str]) -> Callable[[], Any]:
    """A ``wait_for`` check that succeeds once the instance test probe reports ok."""

    def check() -> Any:
        result = api(
            "POST", f"/api/v1/{path}/test", {"plugin_id": plugin_id, "configuration": configuration}
        )
        return result if result.get("ok") else None

    return check


def provision() -> None:
    wait_for("solarr health", lambda: api("GET", "/api/v1/health"), timeout=90.0)
    api(
        "POST",
        "/api/v1/movies",
        {
            "key": "blade-runner",
            "title": "Blade Runner",
            "year": 1982,
            "editions": [{"key": "default", "is_default": True}],
        },
    )
    api(
        "POST",
        "/api/v1/series",
        {
            "key": "show-name",
            "title": "Show Name",
            "episodes": [{"key": "s01e02", "season": 1, "number": 2}],
        },
    )

    indexer_config = {"url": "http://fixture:9080/torznab", "api_key": FIXTURE_API_KEY}
    wait_for(
        "fixture indexer probe",
        probe_ready("indexers", "org.solarr.torznab", indexer_config),
        timeout=60.0,
    )
    api(
        "POST",
        "/api/v1/indexers",
        {
            "key": "controlled",
            "name": "Controlled fixture",
            "plugin_id": "org.solarr.torznab",
            "configuration": indexer_config,
        },
    )

    client_config = {
        "url": "http://qbittorrent:8080",
        "username": "admin",
        "password": "solarr-tracer",
    }

    probe = wait_for(
        "qBittorrent probe",
        probe_ready("download-clients", "org.solarr.qbittorrent", client_config),
        timeout=180.0,
    )
    print(f"tracer: download-client probe: {probe['message']}")
    api(
        "POST",
        "/api/v1/download-clients",
        {
            "key": "qbt",
            "name": "qBittorrent",
            "plugin_id": "org.solarr.qbittorrent",
            "configuration": client_config,
        },
    )


def acquire(target: str, item: str, decoy: str, correct: str, path: str) -> dict[str, Any]:
    record = api("POST", "/api/v1/acquisitions", {"target": target, "items": [item]})
    require(record["state"] == "grabbed", f"{target}: expected grabbed, got {record}")
    require(record["release"]["title"] == correct, f"{target}: wrong release: {record['release']}")
    rejected = [item["title"] for item in record["rejections"]]
    require(decoy in rejected, f"{target}: decoy was not rejected: {rejected}")
    require(record["indexer"] == "controlled", f"{target}: wrong indexer: {record['indexer']}")
    require(
        record["download_client"] == "qbt",
        f"{target}: wrong client: {record['download_client']}",
    )

    def imported() -> Any:
        state = api("POST", f"/api/v1/acquisitions/{record['id']}/import")
        require(state["state"] != "failed", f"{target}: import failed: {state['message']}")
        return state if state["state"] == "imported" else None

    final = wait_for(f"{target} import", imported, timeout=180.0, interval=3.0)
    require(final["files"] == [path], f"{target}: wrong import path: {final['files']}")
    size = container_file_size(path)
    require(size == PAYLOAD_SIZE, f"{target}: imported size {size} != {PAYLOAD_SIZE}")
    print(f"tracer: {target} imported at {path} ({size} bytes)")
    return final


def container_file_size(path: str) -> int:
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            COMPOSE_FILE,
            "exec",
            "-T",
            "solarr",
            "python",
            "-c",
            "import pathlib, sys; print(pathlib.Path(sys.argv[1]).stat().st_size)",
            path,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(result.stdout.strip())


def main() -> int:
    provision()
    movie = acquire("movie/blade-runner", "default", MOVIE_DECOY, MOVIE_CORRECT, MOVIE_PATH)
    episode = acquire("tv/show-name", "s01e02", EPISODE_DECOY, EPISODE_CORRECT, EPISODE_PATH)
    evidence = {
        "movie": movie,
        "episode": episode,
        "instances": {
            "indexers": api("GET", "/api/v1/indexers"),
            "download_clients": api("GET", "/api/v1/download-clients"),
        },
    }
    print(json.dumps(evidence, indent=2, sort_keys=True))
    print("tracer: PASS — both acquisitions imported with the decoys rejected")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except TracerFailure as failure:
        print(f"tracer: FAIL — {failure}", file=sys.stderr)
        raise SystemExit(1) from None
