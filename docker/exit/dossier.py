"""Phase 1D exit dossier driver (ADR-0022 Decision 7).

Runs on the host against the exit compose stack and drives the whole Phase 1
loop over the authenticated native API, with every decision made by real
configuration rather than by defaults:

1. two custom formats and two profiles that score them, each with a cutoff and
   a minimum score, one assigned per target;
2. a torrent acquisition through a real qBittorrent and a usenet acquisition
   through a real SABnzbd, each answered by a fixture that also offers a decoy
   the claim resolver has to reject;
3. the durable queue and its append-only history, read back after the import;
4. item file state, the cutoff-unmet sweep before and after, and the upgrade
   loop declining to act once the cutoff is met.

Stdlib only. Exit code 0 means every assertion held; the JSON it prints is the
dossier's evidence.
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

SOLARR_URL = os.environ.get("SOLARR_URL", "http://127.0.0.1:8990")
SOLARR_API_KEY = os.environ.get("SOLARR_API_KEY", "exit-key")
FIXTURE_API_KEY = os.environ.get("FIXTURE_API_KEY", "fixture-key")
SAB_API_KEY = os.environ.get("SAB_API_KEY", "d05a1e2f3c4b5a69788796a5b4c3d2e1")
COMPOSE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "compose.yaml")
PAYLOAD_SIZE = 65536

MOVIE_TARGET = "movie/blade-runner"
SERIES_TARGET = "tv/show-name"
MOVIE_DECOY = "Blade.Runner.1990.1080p.BluRay.x264-GRP"
MOVIE_CORRECT = "Blade.Runner.1982.1080p.BluRay.x264-GRP"
EPISODE_DECOY = "Show.Name.S05E09.1080p.BluRay.x264-GRP"
EPISODE_CORRECT = "Show.Name.S01E02.1080p.WEB-DL.x265-GRP"
MOVIE_PATH = "/library/Blade Runner (1982)/Blade Runner (1982).mkv"
EPISODE_PATH = "/library/Show Name/Season 01/Show Name - S01E02.mkv"


class DossierFailure(AssertionError):
    pass


class Terminal(DossierFailure):
    """A failure no amount of waiting will change."""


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


def wait_for(label: str, check: Callable[[], Any], timeout: float = 120.0, interval: float = 2.0):
    deadline = time.monotonic() + timeout
    last_error = "no attempt made"
    while time.monotonic() < deadline:
        try:
            value = check()
            if value is not None:
                return value
            last_error = "check returned no result"
        except Terminal:
            raise
        except (HTTPError, URLError, OSError, DossierFailure) as error:
            last_error = str(error)
        time.sleep(interval)
    raise DossierFailure(f"timed out waiting for {label}: {last_error}")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise DossierFailure(message)


def probe_ready(path: str, plugin_id: str, configuration: dict[str, str]) -> Callable[[], Any]:
    def check() -> Any:
        result = api(
            "POST", f"/api/v1/{path}/test", {"plugin_id": plugin_id, "configuration": configuration}
        )
        return result if result.get("ok") else None

    return check


def provision_policy() -> dict[str, Any]:
    """Two formats and two scoring profiles, one assigned per target."""

    api(
        "POST",
        "/api/v1/custom-formats",
        {
            "key": "hevc",
            "name": "HEVC",
            "specifications": [{"kind": "release-title", "parameters": {"pattern": "x265"}}],
        },
    )
    api(
        "POST",
        "/api/v1/custom-formats",
        {
            "key": "avc",
            "name": "AVC",
            "specifications": [{"kind": "release-title", "parameters": {"pattern": "x264"}}],
        },
    )
    profile = api(
        "POST",
        "/api/v1/quality-profiles",
        {
            "key": "exit",
            "name": "Exit dossier",
            "groups": [["hdtv-720p"], ["webdl-1080p"], ["bluray-1080p"]],
            "format_scores": {"hevc": 200, "avc": 50},
            "min_format_score": 10,
            # Anything at 1080p web or better satisfies the dossier, so the
            # upgrade sweep must have nothing to do after both imports.
            "cutoff": "webdl-1080p",
            "cutoff_format_score": 0,
        },
    )
    # The series gets a web-only profile, so the Bluray torrent the torrent
    # fixture also offers for it is refused on quality and the usenet release
    # is the only one left: the decision, not the transport, picks the client.
    web = api(
        "POST",
        "/api/v1/quality-profiles",
        {
            "key": "exit-web",
            "name": "Exit dossier (web only)",
            "groups": [["hdtv-720p"], ["webdl-1080p"]],
            "format_scores": {"hevc": 200, "avc": 50},
            "min_format_score": 10,
            "cutoff": "webdl-1080p",
        },
    )
    api(
        "PUT",
        "/api/v1/quality-profile-assignments",
        {"target": MOVIE_TARGET, "profile": "exit"},
    )
    api(
        "PUT",
        "/api/v1/quality-profile-assignments",
        {"target": SERIES_TARGET, "profile": "exit-web"},
    )
    return {"movie": profile, "series": web}


def provision() -> dict[str, Any]:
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
    profile = provision_policy()

    torznab = {"url": "http://fixture:9080/torznab", "api_key": FIXTURE_API_KEY}
    wait_for("torznab probe", probe_ready("indexers", "org.solarr.torznab", torznab), timeout=60.0)
    api(
        "POST",
        "/api/v1/indexers",
        {
            "key": "torrents",
            "name": "Controlled torrents",
            "plugin_id": "org.solarr.torznab",
            "configuration": torznab,
        },
    )
    newznab = {"url": "http://usenet:9081/newznab", "api_key": FIXTURE_API_KEY}
    wait_for("newznab probe", probe_ready("indexers", "org.solarr.newznab", newznab), timeout=60.0)
    api(
        "POST",
        "/api/v1/indexers",
        {
            "key": "usenet",
            "name": "Controlled usenet",
            "plugin_id": "org.solarr.newznab",
            "configuration": newznab,
        },
    )

    qbittorrent = {
        "url": "http://qbittorrent:8080",
        "username": "admin",
        "password": "solarr-tracer",
    }
    qbt_probe = wait_for(
        "qBittorrent probe",
        probe_ready("download-clients", "org.solarr.qbittorrent", qbittorrent),
        timeout=180.0,
    )
    api(
        "POST",
        "/api/v1/download-clients",
        {
            "key": "qbt",
            "name": "qBittorrent",
            "plugin_id": "org.solarr.qbittorrent",
            "configuration": qbittorrent,
        },
    )
    sabnzbd = {"url": "http://sabnzbd:8080", "api_key": SAB_API_KEY}
    sab_probe = wait_for(
        "SABnzbd probe",
        probe_ready("download-clients", "org.solarr.sabnzbd", sabnzbd),
        timeout=180.0,
    )
    api(
        "POST",
        "/api/v1/download-clients",
        {
            "key": "sab",
            "name": "SABnzbd",
            "plugin_id": "org.solarr.sabnzbd",
            "configuration": sabnzbd,
        },
    )
    print(f"dossier: qBittorrent {qbt_probe['message']}; SABnzbd {sab_probe['message']}")
    return {"profile": profile, "probes": {"qbittorrent": qbt_probe, "sabnzbd": sab_probe}}


def acquire(
    target: str,
    item: str,
    *,
    decoy: str,
    correct: str,
    path: str,
    client: str,
    indexer: str,
    profile: str,
    score: int,
    formats: list[str],
    refused: str | None = None,
) -> dict[str, Any]:
    record = api("POST", "/api/v1/acquisitions", {"target": target, "items": [item]})
    require(record["state"] == "grabbed", f"{target}: expected grabbed, got {record}")
    require(record["release"]["title"] == correct, f"{target}: wrong release: {record['release']}")
    rejected = {entry["title"]: entry["reason"] for entry in record["rejections"]}
    require(decoy in rejected, f"{target}: decoy was not rejected: {rejected}")
    require(record["indexer"] == indexer, f"{target}: wrong indexer: {record['indexer']}")
    require(
        record["download_client"] == client, f"{target}: wrong client: {record['download_client']}"
    )
    require(record["profile"] == profile, f"{target}: wrong profile: {record['profile']}")
    if refused is not None:
        require(refused in rejected, f"{target}: {refused} was not refused: {rejected}")
    require(record["format_score"] == score, f"{target}: score {record['format_score']} != {score}")
    require(
        record["matched_formats"] == formats,
        f"{target}: matched {record['matched_formats']} != {formats}",
    )

    def imported() -> Any:
        state = api("POST", f"/api/v1/acquisitions/{record['id']}/import")
        if state["state"] == "failed":
            # A failed import is terminal: retrying it only hides the reason.
            raise Terminal(f"{target}: import failed: {state['message']}")
        return state if state["state"] == "imported" else None

    final = wait_for(f"{target} import", imported, timeout=300.0, interval=3.0)
    require(final["files"] == [path], f"{target}: wrong import path: {final['files']}")
    size = container_file_size(path)
    require(size == PAYLOAD_SIZE, f"{target}: imported size {size} != {PAYLOAD_SIZE}")

    history = [
        entry["state"] for entry in api("GET", f"/api/v1/acquisitions/{record['id']}/history")
    ]
    require(
        history[0] == "grabbed" and history[-1] == "imported",
        f"{target}: unexpected history: {history}",
    )
    print(f"dossier: {target} imported at {path} ({size} bytes) via {client}")
    return {"record": final, "history": history, "rejections": rejected}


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
    policy = provision()

    unmet_before = api("GET", "/api/v1/cutoff-unmet")
    require(
        {entry["target"] for entry in unmet_before} == {MOVIE_TARGET, SERIES_TARGET},
        f"both targets should want a file: {unmet_before}",
    )

    movie = acquire(
        MOVIE_TARGET,
        "default",
        decoy=MOVIE_DECOY,
        correct=MOVIE_CORRECT,
        path=MOVIE_PATH,
        client="qbt",
        indexer="torrents",
        profile="exit",
        score=50,
        formats=["avc"],
    )
    episode = acquire(
        SERIES_TARGET,
        "s01e02",
        decoy=EPISODE_DECOY,
        correct=EPISODE_CORRECT,
        path=EPISODE_PATH,
        client="sab",
        indexer="usenet",
        profile="exit-web",
        score=200,
        formats=["hevc"],
        # The claim-matching Bluray torrent is refused by the profile, which
        # is why the usenet release is the one that gets grabbed.
        refused="Show.Name.S01E02.1080p.BluRay.x264-GRP",
    )

    files = {entry["target"]: entry for entry in api("GET", "/api/v1/item-files")}
    require(set(files) == {MOVIE_TARGET, SERIES_TARGET}, f"missing item files: {files}")
    require(
        files[MOVIE_TARGET]["quality"] == "bluray-1080p",
        f"movie quality: {files[MOVIE_TARGET]}",
    )
    require(
        files[SERIES_TARGET]["quality"] == "webdl-1080p",
        f"episode quality: {files[SERIES_TARGET]}",
    )

    unmet_after = api("GET", "/api/v1/cutoff-unmet")
    require(unmet_after == [], f"the cutoff should be met everywhere: {unmet_after}")
    upgrades = api("POST", "/api/v1/upgrades")
    require(upgrades == [], f"the upgrade loop should have nothing to do: {upgrades}")

    evidence = {
        "policy": policy,
        "movie": movie,
        "episode": episode,
        "item_files": files,
        "cutoff_unmet_before": unmet_before,
        "cutoff_unmet_after": unmet_after,
        "queue": api("GET", "/api/v1/acquisitions"),
        "history": api("GET", "/api/v1/acquisition-history"),
        "plugins": api("GET", "/api/v1/plugins"),
    }
    print(json.dumps(evidence, indent=2, sort_keys=True))
    print(
        "dossier: PASS — both protocols grabbed, imported, and renamed under a "
        "scored profile; the cutoff sweep and the upgrade loop agree"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except DossierFailure as failure:
        print(f"dossier: FAIL — {failure}", file=sys.stderr)
        raise SystemExit(1) from None
