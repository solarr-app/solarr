from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from threading import Event
from typing import cast
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from websockets.sync.client import connect

from .conftest import run_cli


def _free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return cast(int, listener.getsockname()[1])


def _cli(
    environment: dict[str, str], *arguments: str, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    return run_cli(*arguments, environment=environment, stdin=stdin)


def _cli_process(environment: dict[str, str], *arguments: str) -> subprocess.CompletedProcess[str]:
    """A real CLI process, for invocations that must overlap."""

    return subprocess.run(
        (sys.executable, "-m", "solarr.cli", *arguments),
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )


def _serve(
    database: Path,
    port: int,
    environment: dict[str, str],
    *,
    root_path: str = "",
) -> subprocess.Popen[str]:
    return subprocess.Popen(
        (
            sys.executable,
            "-m",
            "solarr.cli",
            "--database",
            str(database),
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--root-path",
            root_path,
        ),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=environment,
    )


#: Patience, not a startup budget: an exit is caught at once, and startup runs nine
#: discovery interpreters one after another, past 15 s on a saturated machine.
READY_PATIENCE = 60


def _wait_until_ready(server: str, process: subprocess.Popen[str]) -> None:
    request = Request(f"{server}/api/v1/health", headers={"X-Api-Key": "server-secret"})
    deadline = time.monotonic() + READY_PATIENCE
    while time.monotonic() < deadline:
        if process.poll() is not None:
            stdout, stderr = process.communicate()
            raise AssertionError(f"server exited early\nstdout={stdout}\nstderr={stderr}")
        try:
            with urlopen(request, timeout=0.2) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError):
            # A probe that times out while the host finishes starting (its
            # scheduler's first pass runs then) is retried like a refusal.
            time.sleep(0.05)
    raise AssertionError("server did not become ready")


def test_real_server_owns_database_and_stateful_cli_uses_authenticated_http(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret", "SOLARR_URL": server}
    process = _serve(database, port, environment)
    try:
        _wait_until_ready(server, process)

        def add(key: str) -> subprocess.CompletedProcess[str]:
            return _cli_process(environment, "movie", "add", key, "--title", f"Movie {key}")

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(add, "one")
            second = executor.submit(add, "two")
            concurrent = (first.result(), second.result())

        failed = _cli(environment, "movie", "add", "one", "--title", "Movie one")
        later = _cli(environment, "movie", "add", "three", "--title", "Movie three")
        listed = _cli(environment, "movie", "list")
        series = _cli(
            environment,
            "series",
            "add",
            "show",
            "--title",
            "Show Name",
            "--episode",
            "S01E02",
            "--episode",
            "S01E03",
        )
        resolved = _cli(environment, "resolve", "Show.Name.S01E02.1080p.WEB-DL-GROUP")
        resolved_path = _cli(
            environment,
            "resolve-path",
            "Season 1/E02-03 - Episode Title HDTV-720p Proper",
            "--target",
            "tv/show",
        )
        updated = _cli(
            environment,
            "movie",
            "update",
            "three",
            "--title",
            "Updated Movie Three",
        )
        removed = _cli(environment, "movie", "remove", "two")
        explicit = _cli(
            {**environment, "SOLARR_URL": "http://127.0.0.1:1"},
            "--server",
            server,
            "movie",
            "show",
            "one",
        )
        wrong_auth = _cli({**environment, "SOLARR_API_KEY": "wrong"}, "movie", "show", "one")
        unavailable = _cli(
            {**environment, "SOLARR_URL": "http://127.0.0.1:1"},
            "movie",
            "show",
            "one",
        )
        offline_while_owned = _cli(
            environment,
            "--database",
            str(database),
            "movie",
            "add",
            "offline",
            "--title",
            "Offline",
        )

        assert all(item.returncode == 0 for item in concurrent)
        assert failed.returncode == 1
        assert later.returncode == 0
        assert listed.returncode == 0
        assert sorted(item["key"] for item in json.loads(listed.stdout)) == [
            "one",
            "three",
            "two",
        ]
        assert explicit.returncode == 0
        assert series.returncode == 0
        assert resolved.returncode == 0
        assert json.loads(resolved.stdout)["claims"][0]["items"] == ["s01e02"]
        assert resolved_path.returncode == 0
        assert json.loads(resolved_path.stdout)["claims"][0]["items"] == [
            "s01e02",
            "s01e03",
        ]
        assert updated.returncode == 0
        assert json.loads(updated.stdout)["title"] == "Updated Movie Three"
        assert removed.returncode == 0
        assert wrong_auth.returncode == 1 and "API key" in wrong_auth.stderr
        assert unavailable.returncode == 1 and "unavailable" in unavailable.stderr
        assert offline_while_owned.returncode == 1 and "owned" in offline_while_owned.stderr
        assert "server-secret" not in "".join(
            item.stdout + item.stderr
            for item in (
                *concurrent,
                failed,
                later,
                listed,
                explicit,
                series,
                resolved,
                resolved_path,
                updated,
                removed,
                wrong_auth,
                unavailable,
                offline_while_owned,
            )
        )
    finally:
        process.send_signal(signal.SIGINT)
        stdout, stderr = process.communicate(timeout=10)

    assert process.returncode == 0, f"stdout={stdout}\nstderr={stderr}"
    offline_after_shutdown = _cli(
        environment,
        "--database",
        str(database),
        "movie",
        "show",
        "one",
    )
    assert offline_after_shutdown.returncode == 0


def _json_request(
    server: str, method: str, path: str, body: object | None = None
) -> tuple[int, dict[str, str], object]:
    request = Request(
        f"{server}{path}",
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={"Content-Type": "application/json", "X-Api-Key": "server-secret"},
    )
    with urlopen(request, timeout=10) as response:
        # HTTP header names are case-insensitive; keep the message object's
        # own lookup rather than a case-sensitive copy.
        headers = {name.lower(): value for name, value in response.headers.items()}
        return response.status, headers, cast(object, json.loads(response.read()))


def test_real_server_preserves_proxy_compatibility_and_streaming_protocols(
    tmp_path: Path,
) -> None:
    """Exercise Uvicorn's HTTP, WebSocket and streaming transports together."""

    database = tmp_path / "library.db"
    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret", "SOLARR_URL": server}
    process = _serve(database, port, environment, root_path="/proxy/solarr")
    stream_connected = Event()

    def first_invalidation() -> tuple[dict[str, str], dict[str, object]]:
        request = Request(
            f"{server}/api/v1/events",
            headers={"X-Api-Key": "server-secret", "Accept-Encoding": "gzip"},
        )
        with urlopen(request, timeout=5) as response:
            headers = {name.lower(): value for name, value in response.headers.items()}
            stream_connected.set()
            while line := response.readline():
                if line.startswith(b"data:"):
                    return headers, cast(
                        "dict[str, object]",
                        json.loads(line.removeprefix(b"data:").strip()),
                    )
        raise AssertionError("change feed ended before its first invalidation")

    try:
        _wait_until_ready(server, process)

        try:
            urlopen(
                Request(f"{server}/sonarr/signalr/messages/negotiate", method="POST"),
                timeout=5,
            )
        except HTTPError as error:
            assert error.code == 401
        else:
            raise AssertionError("SignalR negotiation accepted an unauthenticated request")

        compat_status, compat_headers, profiles = _json_request(
            server, "GET", "/radarr/API/V3/QualityProfile"
        )
        negotiate_status, _, negotiation = _json_request(
            server,
            "POST",
            "/sonarr/signalr/messages/negotiate?access_token=server-secret",
        )
        connection_id = cast("dict[str, object]", negotiation)["connectionId"]
        assert isinstance(connection_id, str)

        websocket_url = (
            f"ws://127.0.0.1:{port}/sonarr/signalr/messages"
            f"?access_token=server-secret&id={connection_id}"
        )
        with connect(websocket_url, open_timeout=5, close_timeout=5) as websocket:
            websocket.send('{"protocol":"json","version":1}\x1e')
            handshake = websocket.recv(timeout=5)
            version = websocket.recv(timeout=5)

        created_status, _, _ = _json_request(
            server,
            "POST",
            "/api/v1/movies",
            {
                "key": "arrival",
                "title": "Arrival",
                "editions": [{"key": "default", "is_default": True}],
            },
        )
        with ThreadPoolExecutor(max_workers=1) as executor:
            invalidation = executor.submit(first_invalidation)
            assert stream_connected.wait(timeout=30), "change feed did not start"
            for attempt in range(10):
                changed_status, _, _ = _json_request(
                    server,
                    "PUT",
                    "/api/v1/library/movie/arrival/monitoring",
                    {"monitored": bool(attempt % 2)},
                )
                assert changed_status == 200
                if invalidation.done():
                    break
                time.sleep(0.02)
            stream_headers, notice = invalidation.result(timeout=5)
    finally:
        process.send_signal(signal.SIGINT)
        stdout, stderr = process.communicate(timeout=10)

    assert process.returncode == 0, f"stdout={stdout}\nstderr={stderr}"
    assert compat_status == 200
    assert compat_headers["x-application-version"] == "6.3.0.10514"
    assert isinstance(profiles, list)
    assert negotiate_status == 200
    assert handshake == "{}\x1e"
    assert isinstance(version, str)
    assert json.loads(version.removesuffix("\x1e")) == {
        "type": 1,
        "target": "receiveMessage",
        "arguments": [{"body": {"version": "4.0.19.2979"}, "name": "version"}],
    }
    assert created_status == 200
    assert stream_headers["content-type"].startswith("text/event-stream")
    assert stream_headers["x-accel-buffering"] == "no"
    assert "content-encoding" not in stream_headers
    assert notice["scope"] == "library"


def test_compatibility_surface_provisions_indexers_the_native_surface_then_owns(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret", "SOLARR_URL": server}
    process = _serve(database, port, environment)
    try:
        _wait_until_ready(server, process)
        definition: dict[str, object] = {
            "id": 0,
            "enableRss": True,
            "enableAutomaticSearch": True,
            "enableInteractiveSearch": True,
            "priority": 25,
            "name": "controlled (Prowlarr)",
            "implementation": "Torznab",
            "configContract": "TorznabSettings",
            "tags": [],
            "fields": [
                {"name": "baseUrl", "value": "http://127.0.0.1:1/1/"},
                {"name": "apiPath", "value": "/api"},
                {"name": "apiKey", "value": "top-secret"},
                {"name": "categories", "value": [5000]},
            ],
        }
        # The controlled endpoint is deliberately dead, so the save takes the
        # forced retry Prowlarr issues after a validation failure.
        created_status, created_headers, created = _json_request(
            server, "POST", "/sonarr/api/v3/indexer?forceSave=true", definition
        )
        listed_status, _, listed = _json_request(server, "GET", "/sonarr/api/v3/indexer")
        native_status, _, native = _json_request(server, "GET", "/api/v1/indexers")
    finally:
        process.send_signal(signal.SIGINT)
        stdout, stderr = process.communicate(timeout=10)

    assert process.returncode == 0, f"stdout={stdout}\nstderr={stderr}"
    assert created_status == 201
    # Under the real ASGI server, not the test client: uvicorn must not add a
    # Server header of its own next to the emulated upstream one.
    assert created_headers["server"] == "Kestrel"
    assert created_headers["x-application-version"] == "4.0.19.2979"
    assert cast(dict[str, object], created)["id"] == 1
    assert listed_status == 200 and len(cast(list[object], listed)) == 1
    assert native_status == 200
    instances = cast(list[dict[str, object]], native)
    assert [item["key"] for item in instances] == ["sonarr:indexer:1"]
    assert [item["plugin_id"] for item in instances] == ["org.solarr.torznab"]
    assert instances[0]["configuration"] == {
        "url": "http://127.0.0.1:1/1",
        "api_path": "/api",
        "api_key": "********",
        "tv_categories": "5000",
        "movie_categories": "none",
        "audiobook_categories": "none",
    }


def test_stateful_profile_commands_go_through_the_authenticated_http_surface(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret", "SOLARR_URL": server}
    process = _serve(database, port, environment)
    try:
        _wait_until_ready(server, process)
        created = _cli(
            environment,
            "quality-profile",
            "add",
            "web",
            "--name",
            "Web",
            "--group",
            "webdl-1080p",
        )
        assigned = _cli(
            environment, "quality-profile", "assign", "web", "--target", "movie/blade-runner"
        )
        shown = _cli(environment, "quality-profile", "show", "web")
        definitions = _cli(environment, "quality-profile", "definitions")
        updated = _cli(
            environment,
            "quality-profile",
            "update",
            "web",
            "--name",
            "Web HD",
            "--group",
            "webdl-1080p,bluray-1080p",
        )
        # The server owns the database, so an offline profile write must refuse.
        offline = _cli(environment, "--database", str(database), "quality-profile", "list")
    finally:
        process.send_signal(signal.SIGINT)
        process.wait(timeout=10)

    assert created.returncode == 0, created.stderr
    assert json.loads(created.stdout)["groups"] == [["webdl-1080p"]]
    assert json.loads(assigned.stdout)["assigned"] == "web"
    assert json.loads(shown.stdout)["name"] == "Web"
    assert [item["id"] for item in json.loads(definitions.stdout)][:1] == ["unknown"]
    assert json.loads(updated.stdout)["groups"] == [["webdl-1080p", "bluray-1080p"]]
    assert offline.returncode == 1
    assert "owned" in offline.stderr or "lease" in offline.stderr


def test_the_phase_1d_surfaces_are_reachable_from_the_cli_over_http(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret", "SOLARR_URL": server}
    process = _serve(database, port, environment)
    try:
        _wait_until_ready(server, process)
        plugins = _cli(environment, "plugin", "--kind", "download-client")
        added = _cli(
            environment,
            "download-client",
            "add",
            "local",
            "--plugin",
            "org.solarr.qbittorrent",
            "--set",
            "url=http://127.0.0.1:1",
            "--set",
            "username=solarr",
            "--set",
            "password=top-secret",
            "--set",
            "timeout=0.01",
        )
        listed = _cli(environment, "download-client", "list")
        shown = _cli(environment, "download-client", "show", "local")
        # The queue and the upgrade loop answer before anything is in either.
        movie = _cli(environment, "movie", "add", "blade-runner", "--title", "Blade Runner")
        unmet = _cli(environment, "cutoff-unmet")
        files = _cli(environment, "item-file", "list")
        queue = _cli(environment, "acquisition", "list")
        history = _cli(environment, "acquisition", "history")
        unknown = _cli(environment, "acquisition", "show", "404")
        removed = _cli(environment, "download-client", "remove", "local")
        # These surfaces live in the host process, not in the database alone.
        offline = _cli(environment, "--database", str(database), "acquisition", "list")
    finally:
        process.send_signal(signal.SIGINT)
        process.wait(timeout=10)

    assert plugins.returncode == 0, plugins.stderr
    assert {item["plugin_id"] for item in json.loads(plugins.stdout)} == {
        "org.solarr.qbittorrent",
        "org.solarr.sabnzbd",
    }
    assert added.returncode == 0, added.stderr
    # The secret never comes back out of the host.
    assert json.loads(added.stdout)["configuration"]["password"] != "top-secret"
    assert [item["key"] for item in json.loads(listed.stdout)] == ["local"]
    assert json.loads(shown.stdout)["plugin_id"] == "org.solarr.qbittorrent"
    assert movie.returncode == 0, movie.stderr
    assert json.loads(unmet.stdout) == [
        {
            "target": "movie/blade-runner",
            "item": "default",
            "profile": "default",
            "present": None,
            "reason": "no file is present",
        }
    ]
    assert json.loads(files.stdout) == []
    assert json.loads(queue.stdout) == []
    assert json.loads(history.stdout) == []
    assert unknown.returncode == 1
    assert json.loads(removed.stdout) == {"key": "local", "removed": True}
    assert offline.returncode == 1
    assert "needs a running host" in offline.stderr


def test_the_upgrade_loop_and_queue_are_driveable_from_the_cli(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret", "SOLARR_URL": server}
    process = _serve(database, port, environment)
    try:
        _wait_until_ready(server, process)
        _cli(environment, "movie", "add", "blade-runner", "--title", "Blade Runner")
        # No indexer is configured, so the sweep records why it could not grab
        # rather than reporting nothing to do.
        started = _cli(environment, "upgrade", "--target", "movie/blade-runner")
        queue = _cli(environment, "acquisition", "list")
        history = _cli(environment, "acquisition", "history", "1")
        all_status, _, all_history = _json_request(server, "GET", "/api/v1/acquisition-history")
        assert all_status == 200
        assert all_history == json.loads(history.stdout)
        imported = _cli(environment, "acquisition", "import", "1")
        direct = _cli(
            environment,
            "acquisition",
            "start",
            "--target",
            "movie/blade-runner",
            "--item",
            "default",
        )
    finally:
        process.send_signal(signal.SIGINT)
        process.wait(timeout=10)

    records = json.loads(started.stdout)
    assert started.returncode == 1
    assert started.stderr == "error: 1: no indexer returned candidates\n"
    assert [record["state"] for record in records] == ["failed"]
    assert records[0]["message"] == "no indexer returned candidates"
    assert [record["id"] for record in json.loads(queue.stdout)] == ["1"]
    assert [entry["state"] for entry in json.loads(history.stdout)] == ["failed"]
    # A failed acquisition has no transfer to import from, and says so.
    assert imported.returncode == 1
    assert "no active transfer" in imported.stderr
    assert json.loads(direct.stdout)["items"] == ["default"]


def test_real_server_keeps_an_idle_connection_past_the_web_poll_interval(
    tmp_path: Path,
) -> None:
    # The web client polls every 5 s. A server that closes idle connections at
    # 5 s races a browser reusing one for a write (Firefox: NetworkError).
    database = tmp_path / "library.db"
    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret"}
    process = _serve(database, port, environment)
    headers = {"X-Api-Key": "server-secret"}
    try:
        _wait_until_ready(server, process)
        connection = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.request("GET", "/api/v1/health", headers=headers)
            first = connection.getresponse()
            first.read()
            reused = connection.sock
            time.sleep(6)
            # A connection the server closed while idle fails here instead of
            # silently reconnecting.
            connection.request("GET", "/api/v1/health", headers=headers)
            second = connection.getresponse()
            second.read()
            assert connection.sock is reused
        finally:
            connection.close()
    finally:
        process.send_signal(signal.SIGINT)
        process.communicate(timeout=10)

    assert first.status == 200
    assert second.status == 200


def test_a_stop_with_change_feeds_open_ends_them_and_shuts_down_cleanly(tmp_path: Path) -> None:
    # A browser holds its change feed open for as long as the page is. uvicorn
    # waited for it before running the host's shutdown, so a stop lasted until
    # the service manager killed the process, and a feed torn down meanwhile
    # logged FastAPI's keepalive task failing at ERROR.
    database = tmp_path / "library.db"
    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret"}
    process = _serve(database, port, environment)
    feeds: list[HTTPConnection] = []
    try:
        _wait_until_ready(server, process)
        for _ in range(2):
            feed = HTTPConnection("127.0.0.1", port, timeout=10)
            feed.request("GET", "/api/v1/events", headers={"X-Api-Key": "server-secret"})
            feeds.append(feed)
        responses = [feed.getresponse() for feed in feeds]
        assert [response.status for response in responses] == [200, 200]

        stopped = time.monotonic()
        process.send_signal(signal.SIGTERM)
        # Each stream ends from the host's side: a stream cut mid-chunk would
        # raise IncompleteRead here, so reading to the end is the proof.
        for response in responses:
            response.read()
        stdout, stderr = process.communicate(timeout=10)
        elapsed = time.monotonic() - stopped
    finally:
        for feed in feeds:
            feed.close()
        if process.poll() is None:
            process.kill()
            process.communicate()

    # uvicorn raises the signal it caught again once it has shut down, so the
    # process ends by SIGTERM, as a service manager expects; not by a KILL.
    assert process.returncode == -signal.SIGTERM
    # Well under the graceful-shutdown timeout that would otherwise end it.
    assert elapsed < 8
    logged = stdout + stderr
    assert "Application shutdown complete" in logged
    assert "Traceback" not in logged
    assert "ERROR" not in logged


def test_real_server_keeps_the_api_key_out_of_its_access_log(tmp_path: Path) -> None:
    # Seerr and other ecosystem clients authenticate with ``?apikey=`` on
    # every poll; the access log wrote each request line whole.
    database = tmp_path / "library.db"
    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret"}
    process = _serve(database, port, environment)
    try:
        _wait_until_ready(server, process)
        with urlopen(f"{server}/sonarr/api/v3/system/status?apikey=server-secret", timeout=5) as r:
            status = r.status
        with urlopen(f"{server}/radarr/api/v3/system/status?apikey=server-secret", timeout=5) as r:
            radarr = r.status
    finally:
        process.send_signal(signal.SIGINT)
        stdout, stderr = process.communicate(timeout=10)

    # The key in the query string still authenticates, as upstream's does.
    assert (status, radarr) == (200, 200)
    logged = stdout + stderr
    assert '"GET /sonarr/api/v3/system/status?apikey=(removed) HTTP/1.1" 200' in logged
    assert "Logging error" not in logged
    assert "server-secret" not in logged


def test_real_server_without_a_configured_key_generates_one(tmp_path: Path) -> None:
    """``SOLARR_API_KEY`` is optional (ADR-0066): ``serve`` generates and keeps a key."""

    database = tmp_path / "library.db"
    config = tmp_path / "config.toml"
    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {name: value for name, value in os.environ.items() if name != "SOLARR_API_KEY"}
    process = _serve(database, port, environment)
    try:
        deadline = time.monotonic() + READY_PATIENCE
        while not config.exists() and time.monotonic() < deadline:
            assert process.poll() is None, process.communicate()
            time.sleep(0.05)
        key = tomllib.loads(config.read_text())["api_key"]
        status = 0
        while time.monotonic() < deadline:
            try:
                with urlopen(f"{server}/sonarr/api/v3/system/status?apikey={key}", timeout=1) as r:
                    status = r.status
                    break
            except (URLError, TimeoutError):
                time.sleep(0.05)
        with urlopen(
            Request(f"{server}/radarr/api/v3/system/status", headers={"X-Api-Key": key}),
            timeout=5,
        ) as r:
            radarr = r.status
        try:
            urlopen(f"{server}/sonarr/api/v3/system/status?apikey=wrong", timeout=5)
            wrong = 200
        except HTTPError as error:
            wrong = error.code
    finally:
        process.send_signal(signal.SIGINT)
        stdout, stderr = process.communicate(timeout=10)

    assert len(key) == 32 and (config.stat().st_mode & 0o777) == 0o600
    assert (status, radarr, wrong) == (200, 200, 401)
    # The generated key is never printed at startup.
    assert key not in stdout + stderr


def _sign_in(server: str, username: str, password: str) -> int:
    request = Request(
        f"{server}/api/v1/session",
        data=json.dumps({"username": username, "password": password}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=5) as response:
            return cast(int, response.status)
    except HTTPError as error:
        return error.code


def test_user_commands_manage_accounts_with_the_api_key(tmp_path: Path) -> None:
    """``solarr user`` recovers a host from its shell (ADR-0054)."""

    port = _free_port()
    server = f"http://127.0.0.1:{port}"
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret", "SOLARR_URL": server}
    process = _serve(tmp_path / "library.db", port, environment)
    try:
        _wait_until_ready(server, process)

        first_viewer = _cli(
            environment,
            "user",
            "add",
            "kid",
            "--role",
            "viewer",
            "--password-stdin",
            stdin="kids password\n",
        )
        added = _cli(
            environment,
            "user",
            "add",
            "Admin",
            "--role",
            "admin",
            "--password-stdin",
            stdin="first password\n",
        )
        viewer = _cli(
            environment,
            "user",
            "add",
            "kid",
            "--role",
            "viewer",
            "--password-stdin",
            stdin="kids password\n",
        )
        promoted = _cli(environment, "user", "set-role", "KID", "editor")
        last_admin = _cli(environment, "user", "remove", "admin")
        reset = _cli(
            environment,
            "user",
            "set-password",
            "admin",
            "--password-stdin",
            stdin="second password\n",
        )
        listed = _cli(environment, "user", "list")
        removed = _cli(environment, "user", "remove", "kid")
        unknown = _cli(environment, "user", "remove", "nobody")
        offline = _cli(environment, "--database", str(tmp_path / "other.db"), "user", "list")
        # The running host owns its database, so an offline command is refused there.
        owned = _cli(environment, "--database", str(tmp_path / "library.db"), "user", "list")
        old_password = _sign_in(server, "admin", "first password")
        new_password = _sign_in(server, "admin", "second password")
        removed_user = _sign_in(server, "kid", "kids password")
    finally:
        process.send_signal(signal.SIGINT)
        process.communicate(timeout=10)

    assert first_viewer.returncode == 1 and "first account must be an admin" in first_viewer.stderr
    assert added.returncode == 0, added.stderr
    assert json.loads(added.stdout)["role"] == "admin"
    assert "first password" not in added.stdout
    assert viewer.returncode == 0, viewer.stderr
    assert json.loads(promoted.stdout)["role"] == "editor"
    assert last_admin.returncode == 1 and "last admin" in last_admin.stderr
    assert reset.returncode == 0, reset.stderr
    assert [user["username"] for user in json.loads(listed.stdout)] == ["Admin"] + ["kid"]
    assert json.loads(removed.stdout)["removed"] is True
    assert unknown.returncode == 1 and "unknown user" in unknown.stderr
    assert offline.returncode == 0 and json.loads(offline.stdout) == []
    assert owned.returncode == 1 and "owned" in owned.stderr.lower()
    assert (old_password, new_password, removed_user) == (401, 200, 401)


def test_serve_creates_database_and_logs_private_under_umask_077(tmp_path: Path) -> None:
    """Bare-metal serve applies umask 077 so db and logs are not group/world readable."""

    import stat

    import pytest

    if os.name != "posix":
        pytest.skip("POSIX permission bits only")
    database = tmp_path / "library.db"
    port = _free_port()
    environment = {**os.environ, "SOLARR_API_KEY": "server-secret"}
    process = _serve(database, port, environment)
    try:
        _wait_until_ready(f"http://127.0.0.1:{port}", process)
    finally:
        process.send_signal(signal.SIGINT)
        process.communicate(timeout=10)

    logs = tmp_path / "logs"
    assert stat.S_IMODE(database.stat().st_mode) & 0o077 == 0
    assert stat.S_IMODE(logs.stat().st_mode) & 0o077 == 0
    assert stat.S_IMODE((logs / "solarr.txt").stat().st_mode) & 0o077 == 0
