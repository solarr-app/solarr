"""Drive stock Overseerr, Bazarr, Recyclarr, and Notifiarr against real Sonarr and Radarr.

Phase 2 slice 2.0 needs the ecosystem's actual request surface, not a reading of
upstream source. This driver runs on the host, talks only to each tool's own API
(or, for Recyclarr, its CLI), and lets the tool generate every Sonarr/Radarr
request itself. The recording proxy in front of the real Sonarr and Radarr
writes the exchanges; this script slices that journal into one fixture per
scenario.

The library the tools read is seeded first, straight against Sonarr and Radarr
on their published ports, so setup traffic never reaches the journal.

Stdlib only; no Solarr import. Nothing in this file is production code.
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
from typing import Any

COMPOSE = ("docker", "compose", "-f", "docker/compat-capture/compose.yaml")
JOURNAL = os.environ.get("RECORDER_JOURNAL", "docker/compat-capture/runtime/out/traffic.jsonl")
RUNTIME = os.environ.get("CAPTURE_RUNTIME", "docker/compat-capture/runtime")
OUT_DIR = os.environ.get("CAPTURE_OUT", "tests/fixtures/compat_scope")

SONARR = "http://127.0.0.1:28989"
RADARR = "http://127.0.0.1:27878"
# Where the tools reach the surfaces: the recording proxy, never the *arr.
RECORDER = "recorder"
OVERSEERR = "http://127.0.0.1:25055"
BAZARR = "http://127.0.0.1:26767"
NOTIFIARR = "http://127.0.0.1:25454"
# The recorder's own listeners, so the authentication probe below is recorded.
RECORDED_SONARR = "http://127.0.0.1:29989"
RECORDED_RADARR = "http://127.0.0.1:29878"

SONARR_KEY = os.environ.get("SONARR_API_KEY", "b" * 32)
RADARR_KEY = os.environ.get("RADARR_API_KEY", "c" * 32)
OVERSEERR_KEY = os.environ.get("OVERSEERR_API_KEY", "d" * 32)
BAZARR_KEY = os.environ.get("BAZARR_API_KEY", "e" * 32)

# One series and one movie is enough: the tools' library reads are shaped by the
# endpoints, not by the row count.
SERIES = {"term": "Breaking Bad", "tvdbId": 81189, "slug": "breaking-bad"}
MOVIE = {"term": "Blade Runner 2049", "tmdbId": 335984, "slug": "blade-runner-2049"}

# Overseerr's own TMDB id for the request scenario; a different title from the
# seeded movie, so the request has something to add.
REQUEST_TMDB_ID = 78

RECYCLARR_FORMAT_COUNT = 3

# The long-running tools. Only the one under capture stays up: Bazarr polls the
# queue and keeps a SignalR connection alive, which would otherwise pollute every
# other tool's fixture.
TOOLS = {"overseerr": OVERSEERR, "bazarr": BAZARR, "notifiarr": NOTIFIARR}


class DriverError(RuntimeError):
    pass


def request(
    method: str,
    url: str,
    *,
    key_header: tuple[str, str] | None = None,
    payload: object | None = None,
    form: dict[str, str] | None = None,
    timeout: int = 120,
) -> Any:
    body: bytes | None = None
    headers: dict[str, str] = {}
    if payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    elif form is not None:
        body = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    call = urllib.request.Request(url, data=body, method=method)
    if key_header is not None:
        call.add_header(*key_header)
    for name, value in headers.items():
        call.add_header(name, value)
    try:
        with urllib.request.urlopen(call, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise DriverError(f"{method} {url} -> {error.code}: {detail[:600]}") from error
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw.decode("utf-8", "replace")


def sonarr(method: str, path: str, payload: object | None = None) -> Any:
    return request(method, f"{SONARR}{path}", key_header=("X-Api-Key", SONARR_KEY), payload=payload)


def radarr(method: str, path: str, payload: object | None = None) -> Any:
    return request(method, f"{RADARR}{path}", key_header=("X-Api-Key", RADARR_KEY), payload=payload)


def overseerr(method: str, path: str, payload: object | None = None) -> Any:
    return request(
        method, f"{OVERSEERR}{path}", key_header=("X-Api-Key", OVERSEERR_KEY), payload=payload
    )


def bazarr(method: str, path: str, form: dict[str, str] | None = None) -> Any:
    return request(method, f"{BAZARR}{path}", key_header=("X-API-KEY", BAZARR_KEY), form=form)


def compose(*arguments: str, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        (*COMPOSE, *arguments),
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **(env or {})},
    )
    if result.returncode != 0:
        raise DriverError(f"compose {' '.join(arguments)} failed:\n{result.stderr[-1500:]}")
    return result.stdout


def wait_for(url: str) -> None:
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5):
                return
        except (urllib.error.URLError, OSError):
            time.sleep(3)
    raise DriverError(f"{url} never answered")


def only(*wanted: str) -> None:
    """Leave exactly ``wanted`` running among the long-running tools."""

    idle = [service for service in TOOLS if service not in wanted]
    if idle:
        _ = compose("stop", *idle)
    if wanted:
        # --no-deps: recreating the recorder would move it to a new container IP,
        # and the tools cache their DNS answers.
        _ = compose("up", "-d", "--no-deps", *wanted)
        for service in wanted:
            wait_for(f"{TOOLS[service]}/")


def keepalive(entry: dict[str, Any]) -> bool:
    """A SignalR ping, or a WebSocket control frame carrying no message."""

    frame = entry.get("websocket")
    if frame is None:
        return False
    if frame["opcode"] in {"ping", "pong"}:
        return True
    return frame.get("messages") == [{"type": 6}]


def journal_length() -> int:
    if not os.path.exists(JOURNAL):
        return 0
    with open(JOURNAL, encoding="utf-8") as handle:
        return sum(1 for _ in handle)


def read_journal(marker: int) -> list[dict[str, Any]]:
    with open(JOURNAL, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle.read().splitlines()[marker:]]


def settle(marker: int, quiet_seconds: float = 5.0) -> list[dict[str, Any]]:
    """Wait until the journal stops gaining real traffic, then return it all.

    SignalR keepalives never stop while Bazarr holds its connection open, so
    quiet is measured over everything except them; the frames themselves stay in
    the fixture, because slice 2.6 has to answer them.
    """

    def substantive() -> int:
        return sum(1 for entry in read_journal(marker) if not keepalive(entry))

    last = substantive()
    stable_since = time.monotonic()
    while time.monotonic() - stable_since < quiet_seconds:
        time.sleep(0.5)
        current = substantive()
        if current != last:
            last = current
            stable_since = time.monotonic()
    return read_journal(marker)


def operations(exchanges: list[dict[str, Any]]) -> list[str]:
    seen: set[str] = set()
    for entry in exchanges:
        if "websocket" in entry:
            seen.add(f"WS {entry['websocket']['path']} {entry['websocket']['direction']}")
        else:
            seen.add(f"{entry['request']['method']} {entry['request']['path']}")
    return sorted(seen)


def seed_library() -> None:
    """One root folder, one series, and one movie, added straight to the *arrs."""

    for call, path in ((sonarr, "/tv"), (radarr, "/movies")):
        existing = call("GET", "/api/v3/rootfolder") or []
        if not any(folder["path"] == path for folder in existing):
            _ = call("POST", "/api/v3/rootfolder", {"path": path})
    if not sonarr("GET", "/api/v3/series"):
        _ = sonarr(
            "POST",
            "/api/v3/series",
            {
                "tvdbId": SERIES["tvdbId"],
                "title": SERIES["term"],
                "titleSlug": SERIES["slug"],
                "qualityProfileId": 1,
                "languageProfileId": 1,
                "rootFolderPath": "/tv",
                "monitored": True,
                "seasonFolder": True,
                "addOptions": {"monitor": "none", "searchForMissingEpisodes": False},
            },
        )
    if not radarr("GET", "/api/v3/movie"):
        _ = radarr(
            "POST",
            "/api/v3/movie",
            {
                "tmdbId": MOVIE["tmdbId"],
                "title": MOVIE["term"],
                "titleSlug": MOVIE["slug"],
                "qualityProfileId": 1,
                "rootFolderPath": "/movies",
                "monitored": True,
                "minimumAvailability": "released",
                "addOptions": {"searchForMovie": False},
            },
        )
    print(
        f"  library: {len(sonarr('GET', '/api/v3/series'))} series, "
        f"{len(radarr('GET', '/api/v3/movie'))} movie(s)",
        flush=True,
    )


def authentication_probe() -> list[str]:
    """How each surface answers a request with no key and with a wrong one.

    Every tool in the capture presents a valid credential, so nothing else
    records these answers — and a compatibility surface that guesses them is
    guessing the one behaviour a misconfigured user meets first. The driver asks
    directly here; it is the only scenario whose requests are not a tool's own.
    """

    observed: list[str] = []
    for surface, base, key in (
        ("sonarr", RECORDED_SONARR, SONARR_KEY),
        ("radarr", RECORDED_RADARR, RADARR_KEY),
    ):
        for label, attempt in (
            ("no credential", {}),
            ("wrong header", {"header": "not-the-key"}),
            ("wrong query", {"query": "not-the-key"}),
            ("valid header", {"header": key}),
            ("valid query", {"query": key}),
        ):
            url = f"{base}/api/v3/system/status"
            if "query" in attempt:
                url = f"{url}?apikey={attempt['query']}"
            header = ("X-Api-Key", attempt["header"]) if "header" in attempt else None
            try:
                _ = request("GET", url, key_header=header, timeout=30)
                status = "200"
            except DriverError as error:
                status = str(error).split("-> ", 1)[-1].split(":", 1)[0]
            observed.append(f"{surface} {label}: {status}")
    print("  auth probe: " + "; ".join(observed), flush=True)
    return observed


def overseerr_connect() -> None:
    for surface, port, key, directory in (
        ("sonarr", 8989, SONARR_KEY, "/tv"),
        ("radarr", 7878, RADARR_KEY, "/movies"),
    ):
        payload = {
            "hostname": RECORDER,
            "port": port,
            "apiKey": key,
            "useSsl": False,
            "baseUrl": "",
            "activeDirectory": directory,
        }
        answer = overseerr("POST", f"/api/v1/settings/{surface}/test", payload)
        profiles = len(answer.get("profiles", [])) if isinstance(answer, dict) else 0
        print(f"  overseerr {surface} test: {profiles} profile(s) discovered", flush=True)


OVERSEERR_JOBS = ("sonarr-scan", "radarr-scan", "availability-sync")


def overseerr_jobs_idle(timeout: float = 240) -> None:
    """Wait out Overseerr's scans: they run asynchronously after the POST returns."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        jobs = overseerr("GET", "/api/v1/settings/jobs") or []
        running = [job["id"] for job in jobs if job["id"] in OVERSEERR_JOBS and job.get("running")]
        if not running:
            return
        time.sleep(2)
    raise DriverError("overseerr scan jobs never finished")


def overseerr_library() -> None:
    for surface in ("sonarr", "radarr"):
        _ = overseerr("GET", f"/api/v1/service/{surface}")
    for job in OVERSEERR_JOBS:
        try:
            _ = overseerr("POST", f"/api/v1/settings/jobs/{job}/run")
            print(f"  overseerr job {job}: started", flush=True)
        except DriverError as error:
            print(f"  overseerr job {job}: refused ({error})", flush=True)
    overseerr_jobs_idle()


def overseerr_request() -> dict[str, Any]:
    """A real Overseerr request, which is what makes Overseerr write to Radarr."""

    detail = overseerr("GET", f"/api/v1/movie/{REQUEST_TMDB_ID}")
    title = detail.get("title") if isinstance(detail, dict) else "?"
    created = overseerr(
        "POST", "/api/v1/request", {"mediaType": "movie", "mediaId": REQUEST_TMDB_ID}
    )
    print(f"  overseerr requested {title!r}: request {created.get('id')}", flush=True)
    return {"title": title, "request": created}


def bazarr_connect() -> dict[str, Any]:
    status = bazarr("GET", "/api/system/status")
    data = status["data"] if isinstance(status, dict) else {}
    print(
        f"  bazarr sees sonarr {data.get('sonarr_version')} and radarr {data.get('radarr_version')}",
        flush=True,
    )
    return data


def bazarr_sync() -> None:
    for task in ("update_series", "update_movies"):
        _ = bazarr("POST", "/api/system/tasks", {"taskid": task})
        print(f"  bazarr task {task}: queued", flush=True)
    time.sleep(10)
    series = bazarr("GET", "/api/series")
    movies = bazarr("GET", "/api/movies")
    print(
        f"  bazarr enumerated {len(series.get('data', []))} series and "
        f"{len(movies.get('data', []))} movie(s)",
        flush=True,
    )


def recyclarr_config() -> list[str]:
    """Write Recyclarr's config from trash ids Recyclarr itself resolves."""

    listing = compose("run", "--rm", "--no-deps", "recyclarr", "list", "custom-formats", "sonarr")
    ids = [
        line.split("#")[0].strip().removeprefix("- ").strip()
        for line in listing.splitlines()
        if line.strip().startswith("- ") and "#" in line
    ]
    chosen = ids[:RECYCLARR_FORMAT_COUNT]
    if len(chosen) < RECYCLARR_FORMAT_COUNT:
        raise DriverError("recyclarr listed no custom formats to sync")
    formats = "\n".join(f"          - {identifier}" for identifier in chosen)
    config = f"""# Generated by docker/compat-capture/drive.py for the Phase 2 capture.
sonarr:
  capture-sonarr:
    base_url: http://recorder:8989
    api_key: {SONARR_KEY}
    quality_definition:
      type: series
    custom_formats:
      - trash_ids:
{formats}
        assign_scores_to:
          - name: Any

radarr:
  capture-radarr:
    base_url: http://recorder:7878
    api_key: {RADARR_KEY}
    quality_definition:
      type: movie
"""
    path = os.path.join(RUNTIME, "recyclarr", "recyclarr.yml")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        _ = handle.write(config)
    print(f"  recyclarr config: {len(chosen)} custom format(s)", flush=True)
    return chosen


def recyclarr_sync() -> None:
    output = compose("run", "--rm", "recyclarr", "sync")
    if "Configuration Errors" in output or "Exception" in output:
        raise DriverError(f"recyclarr refused the generated config:\n{output[-1500:]}")
    tail = "\n".join(output.strip().splitlines()[-4:])
    print(f"  recyclarr sync:\n    {tail}", flush=True)


def restart(service: str, *, env: dict[str, str] | None = None) -> None:
    _ = compose("up", "-d", "--force-recreate", "--no-deps", service, env=env)


def scenario(name: str, exchanges: list[dict[str, Any]], note: str = "") -> dict[str, Any]:
    surfaces = sorted({entry["surface"] for entry in exchanges})
    print(f"  {name}: {len(exchanges)} exchanges across {surfaces or ['none']}", flush=True)
    entry: dict[str, Any] = {"scenario": name, "surfaces": surfaces, "exchanges": exchanges}
    if note:
        entry["note"] = note
    return entry


def version_of(url: str, key: str) -> str:
    status = request("GET", f"{url}/api/v3/system/status", key_header=("X-Api-Key", key))
    return str(status["version"])


def main() -> int:
    if not os.path.isdir(os.path.dirname(JOURNAL) or "."):
        print(f"journal directory missing: {JOURNAL}", file=sys.stderr)
        return 2
    print("step 0: seed the library the tools will read", flush=True)
    seed_library()

    scenarios: list[dict[str, Any]] = []
    blockers: list[dict[str, str]] = []
    # Each tool answers its own version only while it is the one running, so the
    # manifest is filled in as the capture goes rather than at the end.
    versions: dict[str, str] = {
        "sonarr": version_of(SONARR, SONARR_KEY),
        "radarr": version_of(RADARR, RADARR_KEY),
        "notifiarr": "golift/notifiarr (digest pinned in compose.yaml)",
    }

    print("step 1: authentication probe (driver-issued, not a tool's traffic)", flush=True)
    only()
    marker = journal_length()
    observed = authentication_probe()
    scenarios.append(
        scenario(
            "authentication",
            settle(marker),
            "driver-issued probe: " + "; ".join(observed),
        )
    )

    print("step 2: overseerr connection tests", flush=True)
    only("overseerr")
    versions["overseerr"] = str(request("GET", f"{OVERSEERR}/api/v1/status")["version"])
    marker = journal_length()
    overseerr_connect()
    scenarios.append(scenario("overseerr_connect", settle(marker)))

    print("step 3: overseerr library read", flush=True)
    marker = journal_length()
    overseerr_library()
    scenarios.append(scenario("overseerr_library", settle(marker)))

    print("step 4: overseerr request into radarr", flush=True)
    marker = journal_length()
    try:
        requested = overseerr_request()
        note = f"requested {requested['title']!r} through Overseerr's own API"
    except DriverError as error:
        note = f"blocked: {error}"
        blockers.append(
            {"tool": "overseerr", "scenario": "overseerr_request", "detail": str(error)}
        )
    scenarios.append(scenario("overseerr_request", settle(marker), note))

    print("step 5: bazarr connection test", flush=True)
    only("bazarr")
    marker = journal_length()
    reported = bazarr_connect()
    versions["bazarr"] = str(reported.get("bazarr_version"))
    scenarios.append(
        scenario(
            "bazarr_connect",
            settle(marker),
            f"bazarr reported sonarr {reported.get('sonarr_version')} and "
            f"radarr {reported.get('radarr_version')}",
        )
    )

    print("step 6: bazarr library sync", flush=True)
    marker = journal_length()
    bazarr_sync()
    scenarios.append(scenario("bazarr_library_sync", settle(marker)))

    print("step 7: bazarr signalr session from a cold start", flush=True)
    marker = journal_length()
    restart("bazarr")
    wait_for(f"{BAZARR}/")
    _ = bazarr_connect()
    scenarios.append(scenario("bazarr_signalr", settle(marker)))

    print("step 8: recyclarr sync", flush=True)
    only()
    versions["recyclarr"] = compose("run", "--rm", "--no-deps", "recyclarr", "--version").strip()
    formats = recyclarr_config()
    marker = journal_length()
    recyclarr_sync()
    scenarios.append(
        scenario(
            "recyclarr_sync",
            settle(marker),
            f"synced quality definitions and {len(formats)} custom format(s); "
            f"recyclarr exit output kept in the run log",
        )
    )

    print("step 9: notifiarr from a cold start", flush=True)
    only()
    marker = journal_length()
    restart("notifiarr")
    wait_for(f"{NOTIFIARR}/")
    time.sleep(15)
    notifiarr_exchanges = settle(marker)
    if not notifiarr_exchanges:
        blockers.append(
            {
                "tool": "notifiarr",
                "scenario": "notifiarr_startup",
                "detail": (
                    "the client reaches Sonarr and Radarr only when notifiarr.com instructs it "
                    "to, which needs a real Notifiarr account API key; with a placeholder key it "
                    "logs its *arr configuration and issues no request"
                ),
            }
        )
    scenarios.append(
        scenario(
            "notifiarr_startup",
            notifiarr_exchanges,
            "" if notifiarr_exchanges else "no traffic: see blockers in manifest.json",
        )
    )

    print("step 10: signalr blocked — bazarr degradation experiment", flush=True)
    only("bazarr")
    restart("recorder", env={"RECORDER_BLOCKED": "/signalr"})
    marker = journal_length()
    restart("bazarr")
    wait_for(f"{BAZARR}/")
    degraded_versions = bazarr_connect()
    bazarr_sync()
    scenarios.append(
        scenario(
            "signalr_blocked",
            settle(marker),
            "recorder answered every /signalr path 404; bazarr still reported sonarr "
            f"{degraded_versions.get('sonarr_version')} and radarr "
            f"{degraded_versions.get('radarr_version')} and still synced its library",
        )
    )
    restart("recorder", env={"RECORDER_BLOCKED": ""})

    os.makedirs(OUT_DIR, exist_ok=True)
    for entry in scenarios:
        path = os.path.join(OUT_DIR, f"{entry['scenario']}.json")
        with open(path, "w", encoding="utf-8") as handle:
            _ = handle.write(json.dumps(entry, indent=2) + "\n")
    manifest = {
        "captured_against": dict(sorted(versions.items())),
        "scenarios": [
            {
                "scenario": entry["scenario"],
                "surfaces": entry["surfaces"],
                "exchanges": len(entry["exchanges"]),
                "operations": operations(entry["exchanges"]),
                **({"note": entry["note"]} if "note" in entry else {}),
            }
            for entry in scenarios
        ],
        "blockers": blockers,
    }
    with open(os.path.join(OUT_DIR, "manifest.json"), "w", encoding="utf-8") as handle:
        _ = handle.write(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {len(scenarios)} scenario fixtures to {OUT_DIR}", flush=True)
    if blockers:
        print(f"{len(blockers)} blocker(s) recorded in the manifest", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
