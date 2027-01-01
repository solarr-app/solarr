"""Operating a host from a shell: a real CLI process against a real host.

The routes' own behaviour belongs to their API tests. These own what the CLI adds:
that its arguments arrive as the request the route expects, over real HTTP, and
that the JSON one command prints is what the next command can use.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Generator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Thread
from typing import IO, Any, cast, override

import httpx2
import pytest
import uvicorn

from solarr import __version__
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.plugins.channel import ScriptedCall, ScriptedPluginChannel
from solarr.plugins.registry import ActivationError
from solarr.quality.definitions import DEFAULT_AUDIOBOOK_PROFILE
from solarr_plugin_api import (
    ActivityItem,
    ActivitySnapshot,
    ActivityTarget,
    DownloadRequest,
    MetadataCredit,
    MetadataIdentifier,
    MetadataKind,
    MetadataQuery,
    MetadataResult,
)

from .cli_process import CliProcess
from .conftest import QuietHandler, pipeline_plugins, run_cli, serve

API_KEY = "api-secret"
MOVIE = "movie/tmdb-78"
TERMINAL = ("completed", "failed", "cancelled")


@dataclass(frozen=True)
class Host:
    url: str
    channel: ScriptedPluginChannel
    api: httpx2.Client

    def add(self, kind: str, namespace: str, identifier: str) -> tuple[str, list[str]]:
        """A title in the library, as its target and item keys."""

        added = self.api.post(
            "/api/v1/library",
            json={
                "kind": kind,
                "namespace": namespace,
                "id": identifier,
                "profile": "hd",
                "root_folder": self.api.get("/api/v1/root-folders").json()[0]["path"],
            },
        )
        added.raise_for_status()
        target = cast(str, added.json()["target"])
        detail = self.api.get(f"/api/v1/library/{target}").json()
        return target, [item["key"] for item in detail["items"]]

    def indexer(self, **configuration: str) -> None:
        configured = self.api.post(
            "/api/v1/indexers",
            json={
                "key": "indexer",
                "name": "Controlled indexer",
                "plugin_id": "example.pipeline.indexer",
                "configuration": {
                    "endpoint": "http://controlled.invalid",
                    "protocol": "torrent",
                    **configuration,
                },
            },
        )
        configured.raise_for_status()

    process: CliProcess
    environment: dict[str, str]
    runtime: Runtime

    def cli(self, *arguments: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        # Another process: the host runs in this one, and ``run_cli`` swaps the
        # process-wide environment and streams underneath it. One process answers
        # every call of this module, sparing each its interpreter start.
        return self.process.run(*arguments, environment=self.environment, stdin=stdin)

    def follow(self, *arguments: str, stdout: int = subprocess.PIPE) -> subprocess.Popen[str]:
        return subprocess.Popen(
            (sys.executable, "-m", "solarr.cli", *arguments),
            stdout=stdout,
            stderr=subprocess.PIPE,
            text=True,
            env=self.environment,
        )

    def json(self, *arguments: str, stdin: str | None = None) -> Any:
        result = self.cli(*arguments, stdin=stdin)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)


# Bounded so that a failed test cannot leave a watcher polling after the run has ended.
_BOUNDED_WATCH = ("acquisition", "watch", "--interval", "0.05", "--timeout", "120")


@pytest.fixture(scope="module")
def cli_process() -> Generator[CliProcess]:
    process = CliProcess()
    try:
        yield process
    finally:
        process.close()


@pytest.fixture
def host(tmp_path: Path, cli_process: CliProcess) -> Generator[Host]:
    channel = ScriptedPluginChannel()
    library = tmp_path / "library"
    library.mkdir(exist_ok=True)
    app = create_app(
        tmp_path / "library.db",
        API_KEY,
        library_root=library,
        log_directory=tmp_path / "logs",
        plugins=replace(pipeline_plugins(), channel=channel),
    )
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_config=None, access_log=False)
    )
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        assert time.monotonic() < deadline and thread.is_alive(), "the host did not start"
        time.sleep(0.01)
    port = cast(int, server.servers[0].sockets[0].getsockname()[1])
    url = f"http://127.0.0.1:{port}"
    seeds: tuple[tuple[str, dict[str, object]], ...] = (
        ("/api/v1/quality-profiles", {"key": "hd", "name": "HD", "groups": [["bluray-1080p"]]}),
        ("/api/v1/root-folders", {"path": str(library)}),
        (
            "/api/v1/metadata-providers",
            {
                "key": "controlled",
                "name": "Controlled",
                "plugin_id": "test.controlled-metadata",
                "configuration": {},
            },
        ),
        (
            "/api/v1/download-clients",
            {
                "key": "client",
                "name": "Client",
                "plugin_id": "example.pipeline.client",
                "configuration": {"directory": str(tmp_path / "downloads")},
            },
        ),
    )
    try:
        with httpx2.Client(base_url=url, headers={"X-Api-Key": API_KEY}, timeout=30) as api:
            for path, body in seeds:
                api.post(path, json=body).raise_for_status()
            environment = {**os.environ, "SOLARR_URL": url, "SOLARR_API_KEY": API_KEY}
            runtime = cast(Runtime, app.state.runtime)
            yield Host(url, channel, api, cli_process, environment, runtime)
    finally:
        server.should_exit = True
        thread.join(timeout=30)
        assert not thread.is_alive(), "the host did not stop"


def test_a_season_pack_is_searched_and_grabbed_with_cli_calls_only(host: Host) -> None:
    """The JJK S3 re-grab of 2026-10-25, which needed raw HTTP for both calls."""

    host.indexer(catalog="packsizes:2000")
    target, _ = host.add("series", "tvdb", "81189")
    series = host.json("series", "show", target.partition("/")[2])
    items = [episode["key"] for episode in series["episodes"]]
    assert len(items) == 2
    scope = ("--target", target, "--item", items[0], "--item", items[1])

    # Every --item reaches the host, or a later unknown one would go unnoticed.
    unknown = host.cli("release", "search", "--target", target, "--item", items[0], "--item", "no")
    assert unknown.returncode == 1
    assert "unknown item keys: no" in unknown.stderr

    listed = host.json("release", "search", *scope)
    assert host.json("acquisition", "list") == []  # Asking records nothing.
    pack = next(row for row in listed if row["grabbable"])
    assert "download_url" not in pack
    # People read the name they gave the indexer, not its key.
    table = host.cli("release", "search", *scope, "--output", "text")
    assert "Controlled indexer" in table.stdout, table.stderr
    dispatched: list[DownloadRequest] = []

    def observe(call: ScriptedCall) -> object:
        request = call.arguments[0]
        assert isinstance(request, DownloadRequest)
        dispatched.append(request)
        return call.proceed()

    host.channel.scripts[("*", "add")] = observe

    grabbed = host.json("release", "grab", pack["id"], "--category", "tv")

    assert grabbed["state"] == "grabbed"
    # The host states what the release claims, so this alone cannot prove what was sent.
    assert grabbed["items"] == items
    shown = host.json("acquisition", "show", grabbed["id"])
    assert shown["release"]["title"] == pack["title"]
    assert shown["release"]["size"] == 2000
    assert shown["indexer"] == pack["indexer"]
    # The download client got the chosen release itself, not a fresh search's.
    assert len(dispatched) == 1
    assert dispatched[0].category == "tv"
    assert dispatched[0].release.title == pack["title"]
    assert dispatched[0].release.download_url.startswith("http://controlled.invalid/")


def test_a_grab_uses_server_held_ids_and_refuses_unknown_or_decoy_candidates(host: Host) -> None:
    """Release search omits download_url and release grab accepts only valid IDs."""

    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    scope = ("--target", target, "--item", items[0])
    listed = host.json("release", "search", *scope)
    assert all("download_url" not in row for row in listed)
    chosen = next(row for row in listed if row["grabbable"])
    decoy = next(row for row in listed if not row["grabbable"])

    unknown = host.cli("release", "grab", "not-a-candidate")
    assert unknown.returncode == 1
    assert "unknown or expired" in unknown.stderr

    refused = host.cli("release", "grab", decoy["id"])
    assert refused.returncode == 1
    assert decoy["reason"] in refused.stderr
    assert host.json("acquisition", "list") == []

    grabbed = host.json("release", "grab", chosen["id"])
    assert grabbed["state"] == "grabbed"
    assert [row["id"] for row in host.json("acquisition", "list")] == [grabbed["id"]]


def test_a_grab_that_did_not_start_fails_the_command(host: Host) -> None:
    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    scope = ("--target", target, "--item", items[0])
    listed = host.json("release", "search", *scope)
    chosen = next(row for row in listed if row["grabbable"])

    def no_answer(_call: ScriptedCall) -> object:
        raise TimeoutError

    # The client may hold the download, so this must not read as a plain failure.
    host.channel.scripts[("*", "add")] = no_answer
    unknown = host.cli("release", "grab", chosen["id"])
    assert unknown.returncode == 1
    assert "download dispatch status is unknown" in unknown.stderr
    del host.channel.scripts[("*", "add")]

    # Answered 201 with a failed entry: a script chaining on the exit status must stop.
    host.api.delete("/api/v1/download-clients/client").raise_for_status()
    failed = host.cli("release", "grab", chosen["id"])
    assert failed.returncode == 1
    assert json.loads(failed.stdout)["state"] == "failed"
    assert "no download client accepts protocol" in failed.stderr


def test_a_search_is_started_followed_joined_and_cancelled(host: Host) -> None:
    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    scope = ("--target", target, "--item", items[0])
    entered, release = Event(), Event()

    def stall(call: ScriptedCall) -> object:
        entered.set()
        # Longer than the slowest CLI calls under load; the `finally` always releases it.
        release.wait(300)
        return call.proceed()

    host.channel.scripts[("*", "search")] = stall
    try:
        started = host.json("search", "start", *scope, "--category", "movies")
        assert started["target"] == target
        assert started["items"] == items
        assert started["category"] == "movies"
        assert entered.wait(10)

        # The same request joins the running search rather than starting another.
        joined = host.json("search", "start", *scope, "--category", "movies")
        assert joined["id"] == started["id"]
        # A different one is refused, and the refusal names what to follow.
        busy = host.cli("search", "start", *scope, "--category", "other")
        assert busy.returncode == 1
        assert "search_busy" in busy.stderr
        assert started["id"] in busy.stderr

        shown = host.json("search", "show", started["id"])
        assert shown["id"] == started["id"]
        assert shown["state"] not in TERMINAL

        assert host.json("search", "cancel", started["id"])["cancel_requested"] is True
    finally:
        release.set()
    assert _finished(host, started["id"])["outcome"] == "cancelled"
    assert host.json("acquisition", "list") == []

    del host.channel.scripts[("*", "search")]
    again = host.json("search", "start", *scope)
    assert again["id"] != started["id"]
    finished = _finished(host, again["id"])
    assert finished["state"] == "completed"
    assert host.json("acquisition", "show", finished["acquisition"])["state"] == "grabbed"

    unknown = host.cli("search", "show", "no-such-search")
    assert unknown.returncode == 1
    assert "no-such-search" in unknown.stderr


def _finished(host: Host, identifier: str) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while True:
        shown = host.json("search", "show", identifier)
        if shown["state"] in TERMINAL:
            return shown
        assert time.monotonic() < deadline, shown
        time.sleep(0.05)


def test_a_title_is_scored_against_a_profile(host: Host) -> None:
    host.api.post(
        "/api/v1/custom-formats",
        json={
            "key": "hevc",
            "name": "HEVC",
            "specifications": [{"kind": "release-title", "parameters": {"pattern": "x265"}}],
        },
    ).raise_for_status()
    host.api.post(
        "/api/v1/quality-profiles",
        json={
            "key": "web",
            "name": "Web",
            "groups": [["webdl-1080p"]],
            "format_scores": {"hevc": 40},
        },
    ).raise_for_status()
    title = "Blade.Runner.1982.1080p.WEBDL.x265-GROUP"

    scored = host.json("custom-format", "test", title, "--profile", "web", "--size", "700")
    unscored = host.json("custom-format", "test", title)
    other = host.json(
        "custom-format", "test", "Blade.Runner.1982.1080p.WEBDL.x264-GROUP", "--profile", "web"
    )

    assert scored["profile"] == "web"
    assert scored["size"] == 700
    assert scored["score"] == 40
    # No profile is a different answer from a total of zero.
    assert unscored["score"] is None
    assert other["score"] == 0

    unknown = host.cli("custom-format", "test", title, "--profile", "nope")
    assert unknown.returncode == 1
    assert "nope" in unknown.stderr


def test_a_subtitle_language_format_is_written_and_scored_from_the_cli(host: Host) -> None:
    """The condition is reachable without the web UI."""

    added = host.cli(
        "custom-format",
        "add",
        "other-subs",
        "--name",
        "Other subtitles only",
        "--specification",
        "subtitle-language,language=english,others_only=true",
    )
    assert added.returncode == 0, added.stderr
    host.api.post(
        "/api/v1/quality-profiles",
        json={
            "key": "anime",
            "name": "Anime",
            "groups": [["bluray-1080p"]],
            "format_scores": {"other-subs": -10000},
        },
    ).raise_for_status()

    tested = host.json(
        "custom-format",
        "test",
        "[Group] Jigokuraku - 05 [BDRip 1080p][Sub. Español]",
        "--profile",
        "anime",
    )

    assert tested["release"]["subtitle_languages"] == ["spanish"]
    assert tested["score"] == -10000


def _grabbed(host: Host, *scope: str) -> dict[str, Any]:
    """One grabbed queue entry for the scope, through the commands a person would use."""

    listed = host.json("release", "search", *scope)
    chosen = next(row for row in listed if row["accepted"] and row["grabbable"])
    return host.json("release", "grab", chosen["id"])


def test_an_unused_download_is_listed_and_removed_with_cli_calls_only(
    host: Host, tmp_path: Path
) -> None:
    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    entry = _grabbed(host, "--target", target, "--item", items[0])
    # An *arr client clears the entry and leaves the transfer: setup, not the
    # workflow under test.
    host.api.delete(
        f"/radarr/api/v3/queue/{entry['id']}",
        params={"removeFromClient": "false", "blocklist": "false"},
    ).raise_for_status()
    payload = next((tmp_path / "downloads").glob("*.mkv"))

    unused = host.json("download-transfer", "unused")
    assert unused["unlisted"] == []
    [row] = unused["transfers"]
    assert (row["client"], row["acquisition"]) == ("client", None)
    transfer = f"{row['client']}:{row['handle']}"

    removed = host.json("download-transfer", "remove", transfer)
    assert removed["outcomes"] == [
        {"client": "client", "handle": row["handle"], "removed": True, "error": None}
    ]
    assert not payload.exists()
    assert host.json("download-transfer", "unused")["transfers"] == []

    # Gone now: the host answers, and the command exits 1 naming why.
    again = host.cli("download-transfer", "remove", transfer)
    assert again.returncode == 1
    assert "it is not one of this client's own downloads" in again.stderr
    assert json.loads(again.stdout)["failed"] == 1
    malformed = host.cli("download-transfer", "remove", row["handle"])
    assert malformed.returncode != 0
    assert "expected CLIENT:HANDLE" in malformed.stderr


def test_an_optional_media_kind_is_switched_on_and_off(host: Host) -> None:
    def audiobooks() -> object:
        return next(row for row in host.json("media-kind", "list") if row["id"] == "audiobook")[
            "enabled"
        ]

    assert audiobooks() is False
    assert host.json("media-kind", "enable", "audiobook")["enabled"] is True
    assert audiobooks() is True
    assert host.json("media-kind", "disable", "audiobook")["enabled"] is False
    refused = host.cli("media-kind", "disable", "movie")
    assert refused.returncode != 0
    assert "cannot be turned off" in refused.stderr


def test_a_release_is_blocked_listed_and_forgotten(host: Host) -> None:
    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    scope = ("--target", target, "--item", items[0])
    entry = _grabbed(host, *scope)

    blocked = host.json("blocklist", "add", entry["id"], "--reason", "bad audio")
    assert (blocked["blocked"], blocked["failed"]) == (1, 0)
    # Blocking alone leaves the queue entry, since --remove was not asked for.
    assert [row["id"] for row in host.json("acquisition", "list")] == [entry["id"]]

    listed = host.json("blocklist", "list", "--target", target, "--page-size", "1")
    assert listed["page_size"] == 1
    assert [row["reason"] for row in listed["items"]] == ["bad audio"]
    assert host.json("blocklist", "list", "--target", "movie/other")["items"] == []
    identifier = listed["items"][0]["id"]
    # The block is what the next search sees.
    searched = host.json("release", "search", *scope)
    assert identifier in [row["blocklist_id"] for row in searched]

    partly = host.cli("blocklist", "unblock", identifier, "no-such-entry")
    assert partly.returncode == 1
    assert "no blocklist entry for: no-such-entry" in partly.stderr
    answer = json.loads(partly.stdout)
    assert [row["id"] for row in answer["removed"]] == [identifier]
    assert host.json("blocklist", "list")["items"] == []

    # Every follow-up is its own opt-in: --remove clears the entry too.
    again = host.json("blocklist", "add", entry["id"], "--remove")
    assert again["blocked"] == 1
    assert host.json("acquisition", "list") == []
    identifier = host.json("blocklist", "list")["items"][0]["id"]
    assert host.json("blocklist", "remove", identifier)["id"] == identifier
    assert host.json("blocklist", "list")["items"] == []
    assert host.cli("blocklist", "remove", identifier).returncode == 1

    refused = host.cli("blocklist", "add", "no-such-entry")
    assert refused.returncode == 1
    assert json.loads(refused.stdout)["failed"] == 1
    assert refused.stderr.startswith("error: no-such-entry: ")

    # The host counts these as blocked, so only the steps themselves can say they failed.
    second = _grabbed(host, *scope)
    live = host.cli("blocklist", "add", second["id"], "--search")
    assert live.returncode == 1
    outcome = json.loads(live.stdout)
    assert (outcome["blocked"], outcome["failed"]) == (1, 0)
    assert outcome["outcomes"][0]["search_error"] in live.stderr

    def refuse_removal(_call: ScriptedCall) -> object:
        raise ActivationError("the client refused")

    host.channel.scripts[("*", "remove")] = refuse_removal
    stuck = host.cli("blocklist", "add", second["id"], "--remove")
    assert stuck.returncode == 1
    outcome = json.loads(stuck.stdout)
    assert (outcome["blocked"], outcome["failed"]) == (1, 0)
    # The entry is gone, but the client never agreed to stop the transfer.
    assert outcome["outcomes"][0]["removed"] is True
    assert "the client refused" in stuck.stderr


@pytest.mark.parametrize(
    "command",
    [
        ("search", "show", ""),
        ("search", "cancel", " "),
        ("blocklist", "remove", ""),
        ("acquisition", "retry", ""),
    ],
)
def test_a_blank_id_is_refused_before_it_addresses_another_route(
    host: Host, command: tuple[str, ...]
) -> None:
    refused = host.cli(*command)
    assert refused.returncode == 1
    assert refused.stderr == "error: ID must not be blank\n"


def test_the_queue_is_filtered_read_and_retried(host: Host) -> None:
    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    scope = ("--target", target, "--item", items[0])

    def refuse(_call: ScriptedCall) -> object:
        raise ActivationError("the client refused")

    # A failed entry answers with success, so each command has to say it failed.
    host.channel.scripts[("*", "add")] = refuse
    failed = host.cli("acquisition", "start", *scope)
    assert failed.returncode == 1
    first = json.loads(failed.stdout)
    assert first["state"] == "failed"
    assert "the client refused" in failed.stderr
    failed_retry = host.cli("acquisition", "retry", first["id"])
    assert failed_retry.returncode == 1
    assert json.loads(failed_retry.stdout)["state"] == "failed"

    dispatched: list[DownloadRequest] = []

    def observe(call: ScriptedCall) -> object:
        request = call.arguments[0]
        assert isinstance(request, DownloadRequest)
        dispatched.append(request)
        return call.proceed()

    host.channel.scripts[("*", "add")] = observe
    entry = host.json("acquisition", "retry", first["id"], "--category", "again")
    assert entry["state"] == "grabbed"
    assert entry["id"] != first["id"]
    assert [item.category for item in dispatched] == ["again"]

    queue = host.json("queue", "--state", "grabbed", "--target", target)
    assert [row["id"] for row in queue["items"]] == [entry["id"]]
    both = host.json("queue", "--state", "grabbed", "--state", "failed")["items"]
    assert {first["id"], entry["id"]} <= {row["id"] for row in both}
    assert host.json("queue", "--target", "movie/other")["items"] == []
    assert host.json("queue", "--state", "imported")["items"] == []
    assert host.json("queue", "--page-size", "1", "--current")["page_size"] == 1
    unknown = host.cli("queue", "--state", "lost")
    assert unknown.returncode == 1
    assert "'lost' is not an acquisition state" in unknown.stderr

    assert host.json("acquisition", "download", entry["id"])["telemetry"] is None
    assert host.json("acquisition", "download", entry["id"], "--details")["available"] is True

    assert host.json("acquisition", "reconcile")["applied"] is False
    assert host.json("acquisition", "reconcile", "--apply")["applied"] is True


def test_the_host_reports_its_health_status_and_logs(host: Host) -> None:
    assert host.json("status")["version"] == __version__
    assert "checks" in host.json("health")

    logs = host.json("logs", "--level", "error", "--component", "none", "--page-size", "1")
    assert logs["page_size"] == 1
    refused = host.cli("logs", "--level", "loud")
    assert refused.returncode == 1
    # The host's own reason and the field, rather than a bare status.
    assert "level:" in refused.stderr
    assert "HTTP 422" not in refused.stderr


def _add_found(host: Host, term: str, *options: str) -> dict[str, Any]:
    """Add what a search for ``term`` found, through the commands a person would use."""

    candidate = host.json("metadata", "search", term)["candidates"][0]
    return host.json(
        "library",
        "add",
        "--media-kind",
        candidate["kind"],
        "--namespace",
        candidate["namespace"],
        "--id",
        candidate["id"],
        "--root-folder",
        host.json("root-folder", "list")[0]["path"],
        "--profile",
        "hd",
        *options,
    )


def _titles(host: Host, *filters: str) -> list[str]:
    return [row["title"] for row in host.json("library", "list", *filters)["items"]]


def test_titles_are_found_added_and_listed_with_cli_calls_only(host: Host) -> None:
    only_movies = host.json("metadata", "search", "b", "--media-kind", "movie", "--limit", "1")
    assert [row["title"] for row in only_movies["candidates"]] == ["Blade Runner"]

    # Audiobooks have no source here, which is not why nothing matched.
    host.json("media-kind", "enable", "audiobook")
    nothing = host.json("metadata", "search", "no such title")
    assert (nothing["candidates"], nothing["searched"]) == ([], ["movie", "series"])
    assert [row["kind"] for row in nothing["unavailable"]] == ["audiobook"]
    asked = host.cli("metadata", "search", "no such title", "--media-kind", "audiobook")
    assert asked.returncode == 1
    assert json.loads(asked.stdout)["unavailable"][0]["reason"] in asked.stderr

    movie = _add_found(host, "blade", "--no-monitored")
    assert movie["created"] is True
    # A lost answer can be retried: the same title comes back, not a second one.
    repeated = _add_found(host, "blade")
    assert (repeated["target"], repeated["created"]) == (movie["target"], False)
    series = _add_found(host, "breaking")
    assert host.json("library", "show", movie["target"])["monitored"] is False
    assert host.json("library", "show", series["target"])["monitored"] is True

    assert _titles(host, "--query", "blade") == ["Blade Runner"]
    assert _titles(host, "--media-kind", "series") == ["Breaking Bad"]
    assert _titles(host, "--no-monitored") == ["Blade Runner"]
    assert _titles(host, "--monitored") == ["Breaking Bad"]
    assert _titles(host, "--missing-only") == ["Breaking Bad"]
    assert _titles(host, "--cutoff-unmet") == []
    assert _titles(host, "--sort", "title", "--descending") == ["Breaking Bad", "Blade Runner"]
    assert _titles(host, "--sort", "title", "--no-descending") == ["Blade Runner", "Breaking Bad"]
    assert host.json("library", "list", "--page-size", "1")["total"] == 2

    def refuse_series(call: ScriptedCall) -> object:
        query = call.arguments[0]
        if isinstance(query, MetadataQuery) and query.kind.value == "series":
            raise ActivationError("the provider refused")
        return call.proceed()

    # What was found is still an answer, and the kind it could not ask is named in it.
    host.channel.scripts[("*", "search")] = refuse_series
    partly = host.json("metadata", "search", "b")
    del host.channel.scripts[("*", "search")]
    assert [row["title"] for row in partly["candidates"]] == ["Blade Runner"]
    # The controlled provider knows no audiobooks either.
    assert [row["kind"] for row in partly["unavailable"]] == ["audiobook", "series"]
    # A source that failed leaves "nothing matched" unsaid.
    host.channel.scripts[("*", "search")] = refuse_series
    failed = host.cli("metadata", "search", "no such title")
    del host.channel.scripts[("*", "search")]
    assert failed.returncode == 1
    assert "the provider refused" in failed.stderr

    # With nobody to ask, no results would read as "nothing matched".
    host.api.delete("/api/v1/metadata-providers/controlled").raise_for_status()
    unasked = host.cli("metadata", "search", "blade", "--media-kind", "movie")
    assert unasked.returncode == 1
    answer = json.loads(unasked.stdout)
    assert answer["candidates"] == []
    assert answer["unavailable"][0]["reason"] in unasked.stderr


def test_what_a_title_watches_and_waits_for_changes_through_the_cli(host: Host) -> None:
    series = _add_found(host, "breaking")["target"]
    movie = _add_found(host, "blade")["target"]
    items = [item["key"] for item in host.json("library", "show", series)["items"]]
    assert len(items) > 1

    assert host.json("library", "monitoring", series, "--no-monitored")["monitored"] is False
    assert host.json("library", "show", series)["monitored"] is False
    assert host.json("library", "monitoring", series, "--monitored")["monitored"] is True

    host.json("library", "monitoring", series, "--unmonitor-item", items[0])
    shown = host.json("library", "show", series)["items"]
    assert {item["key"]: item["monitored"] for item in shown} == {
        items[0]: False,
        **{key: True for key in items[1:]},
    }
    # Naming one item leaves the title, and the others, as they were.
    host.json("library", "monitoring", series, "--monitor-item", items[0])
    assert all(item["monitored"] for item in host.json("library", "show", series)["items"])
    both = ("--monitor-item", items[0], "--unmonitor-item", items[0])
    assert "both monitored" in host.cli("library", "monitoring", series, *both).stderr
    assert host.cli("library", "monitoring", series, "--monitor-item", "nope").returncode == 1

    future = host.json("library", "monitoring", series, "--preset", "future")
    assert future["monitoring"]["preset"] == "future"
    shown = host.json("library", "show", series)
    assert [item["key"] for item in shown["items"] if item["monitored"]] == shown["future_items"]

    preset = host.json("library", "monitoring", series, "--preset", "none")
    assert preset["monitoring"]["preset"] == "none"
    assert not any(item["monitored"] for item in host.json("library", "show", series)["items"])

    stages = host.json("library", "show", movie)["availability"]["stages"]
    chosen = stages[-1]
    assert host.json("library", "availability", movie, chosen)["availability"]["minimum"] == chosen
    assert host.json("library", "show", movie)["availability"]["minimum"] == chosen
    # A series holds nothing back, so the host refuses rather than store it.
    assert host.cli("library", "availability", series, chosen).returncode == 1

    refreshed = host.json("library", "refresh", movie)
    assert refreshed["title"] == "Blade Runner"
    assert host.cli("library", "refresh", "movie/no-such-title").returncode == 1
    assert len(host.json("library", "media", movie)) == 0


def test_tags_are_managed_and_assigned_through_the_cli(host: Host) -> None:
    movie = _add_found(host, "blade")["target"]
    series = _add_found(host, "breaking")["target"]

    created = host.json("tag", "add", "keep")
    other = host.json("tag", "add", "later")
    tag = str(created["id"])
    assert host.json("tag", "rename", tag, "kept")["label"] == "kept"
    assert {row["label"] for row in host.json("tag", "list")} == {"kept", "later"}

    assigned = host.json("library", "set-tags", movie, tag, str(other["id"]))
    assert set(assigned["tag_ids"]) == {created["id"], other["id"]}
    assert set(host.json("library", "tags", movie)["tag_ids"]) == {created["id"], other["id"]}
    assert _titles(host, "--tag-id", tag) == ["Blade Runner"]
    assert host.json("library", "tags", series)["tag_ids"] == []

    busy = host.cli("tag", "remove", tag)
    assert busy.returncode == 1
    assert "HTTP" not in busy.stderr

    assert host.json("library", "clear-tags", movie)["tag_ids"] == []
    assert host.json("library", "tags", movie)["tag_ids"] == []
    assert host.json("tag", "remove", tag)["removed"] is True
    assert [row["label"] for row in host.json("tag", "list")] == ["later"]


def test_a_series_season_title_is_set_and_read_through_the_cli(host: Host) -> None:
    key = str(_add_found(host, "breaking")["target"]).split("/", 1)[1]

    saved = host.json(
        "series", "set-aliases", key, "--alias", "2:1=Second Arc", "--alias", "Show (2008)"
    )

    stated: list[dict[str, object]] = [
        {"title": "Second Arc", "season": 2, "scene_season": 1, "shared_with": []},
        {"title": "Show (2008)", "season": None, "scene_season": None, "shared_with": []},
    ]
    # The series held no other title, so the edit removed none.
    assert saved == {"key": key, "aliases": stated, "removed": []}
    assert host.api.get(f"/api/v1/series/{key}/aliases").json()["aliases"] == stated
    assert host.json("series", "aliases", key)["aliases"] == stated

    # A title repeated for another season is held once for each.
    repeated = host.json(
        "series", "set-aliases", key, "--alias", "2:1=Second Arc", "--alias", "5:2=Second Arc"
    )["aliases"]
    assert [(one["title"], one["season"], one["scene_season"]) for one in repeated] == [
        ("Second Arc", 2, 1),
        ("Second Arc", 5, 2),
    ]
    host.json("series", "set-aliases", key, "--alias", "2:1=Second Arc", "--alias", "Show (2008)")

    # The host refuses two titles that bind alike; the command refuses a bad season itself.
    clash = host.cli(
        "series", "set-aliases", key, "--alias", "2=Second Arc", "--alias", "second arc!"
    )
    assert clash.returncode == 1
    assert "ambiguous title binding" in clash.stderr
    for alias in ("-1=Second Arc", "2:=Second Arc", ":1=Second Arc"):
        malformed = host.cli("series", "set-aliases", key, f"--alias={alias}")
        assert malformed.returncode == 1
        assert "[SEASON[:SCENE]=]TITLE" in malformed.stderr
    assert host.json("series", "aliases", key)["aliases"] == stated

    assert host.json("series", "set-aliases", key)["aliases"] == []
    assert host.api.get(f"/api/v1/series/{key}/aliases").json()["aliases"] == []


def test_a_series_scene_numbering_is_set_and_read_through_the_cli(host: Host) -> None:
    """How release names number episodes, entered from a shell."""

    key = str(_add_found(host, "breaking")["target"]).split("/", 1)[1]
    episodes = [row["key"] for row in host.api.get(f"/api/v1/series/{key}").json()["episodes"]]
    first, second = episodes[0], episodes[1]

    saved = host.json(
        "series", "set-scene-numbers", key, "--scene", f"{second}=2x1@14", "--scene", f"{first}=@5"
    )

    stated: list[dict[str, object]] = [
        {
            "episode": first,
            "season": None,
            "number": None,
            "absolute": 5,
            "source": "manual",
            "unverified": False,
        },
        {
            "episode": second,
            "season": 2,
            "number": 1,
            "absolute": 14,
            "source": "manual",
            "unverified": False,
        },
    ]
    assert saved == {"key": key, "scene_numbers": stated}
    assert host.api.get(f"/api/v1/series/{key}/scene-numbers").json()["scene_numbers"] == stated
    assert host.json("series", "scene-numbers", key)["scene_numbers"] == stated

    # The host refuses an episode the series lacks; the command refuses bad syntax itself.
    unknown = host.cli("series", "set-scene-numbers", key, "--scene", "s99e99=1x1")
    assert unknown.returncode == 1
    assert "names no episode" in unknown.stderr
    malformed = host.cli("series", "set-scene-numbers", key, "--scene", f"{first}=2")
    assert malformed.returncode == 1
    assert "EPISODE=SEASONxNUMBER" in malformed.stderr
    assert host.json("series", "scene-numbers", key)["scene_numbers"] == stated

    assert host.json("series", "set-scene-numbers", key)["scene_numbers"] == []


def test_a_scene_number_addresses_an_episode_key_holding_an_equals_sign() -> None:
    """A key the API created may hold ``=``; the numbering after the last never does."""

    from solarr_cli.bodies import scene_number

    parsed = scene_number("odd=key=2x1@14")
    assert (parsed.episode, parsed.season, parsed.number, parsed.absolute) == ("odd=key", 2, 1, 14)
    with pytest.raises(ValueError, match="invalid scene number"):
        scene_number("2x1")


def test_many_titles_are_edited_and_any_missed_is_named(host: Host) -> None:
    movie = _add_found(host, "blade")["target"]
    series = _add_found(host, "breaking")["target"]
    both = ("--target", movie, "--target", series)

    assert host.json("library", "bulk-edit", *both, "--no-monitored")["applied"] == 2
    assert host.json("library", "show", movie)["monitored"] is False
    assert host.json("library", "show", series)["monitored"] is False

    host.api.post(
        "/api/v1/quality-profiles", json={"key": "sd", "name": "SD", "groups": [["dvd"]]}
    ).raise_for_status()
    host.json("library", "bulk-edit", *both, "--profile", "sd")
    assert host.json("library", "show", movie)["assigned_profile"] == "sd"
    # Saying nothing about the profile is not clearing it.
    host.json("library", "bulk-edit", *both, "--monitored")
    assert host.json("library", "show", movie)["assigned_profile"] == "sd"
    host.json("library", "bulk-edit", *both, "--clear-profile")
    assert host.json("library", "show", movie)["assigned_profile"] is None

    conflicting = host.cli("library", "bulk-edit", *both, "--profile", "sd", "--clear-profile")
    assert conflicting.returncode == 1
    assert "--clear-profile" in conflicting.stderr

    partly = host.cli("library", "bulk-edit", *both, "--target", "movie/gone", "--no-monitored")
    assert partly.returncode == 1
    assert json.loads(partly.stdout)["applied"] == 2
    assert partly.stderr.startswith("error: movie/gone: ")


def _imported_file(host: Host, term: str) -> tuple[str, Path]:
    """A title with one imported file, as its target and that file's path."""

    target = _add_found(host, term)["target"]
    item = host.json("library", "show", target)["items"][0]["key"]
    entry = _grabbed(host, "--target", target, "--item", item)
    host.json("acquisition", "import", entry["id"])
    return target, Path(host.json("item-file", "list", "--target", target)[0]["path"])


def test_listed_files_read_as_a_table_with_nothing_left_out(host: Host) -> None:
    host.indexer()
    _imported_file(host, "blade")

    shown = host.cli("item-file", "list", "--output", "text")

    assert shown.returncode == 0
    header, _row = shown.stdout.splitlines()
    assert header.split() == [
        "TARGET",
        "ITEM",
        "PATH",
        "QUALITY",
        "SIZE",
        "SCORE",
        "RELEASE",
        "ACQUISITION",
    ]


def test_a_forgotten_file_is_deleted_only_when_asked(host: Host) -> None:
    host.indexer()
    movie, placed = _imported_file(host, "blade")
    [stored] = host.json("item-file", "list", "--target", movie)
    item = f"{movie}/{stored['item']}"

    # A folder nothing can be removed from: the file stays, and stays tracked.
    placed.parent.chmod(0o500)
    try:
        failed = host.cli("item-file", "forget", item, "--delete-file")
    finally:
        placed.parent.chmod(0o755)
    assert failed.returncode == 1
    assert json.loads(failed.stdout)["status"] == "failed"
    assert failed.stderr.startswith("error: ")
    assert placed.is_file()
    assert host.json("item-file", "show", item)["path"] == str(placed)

    assert host.json("item-file", "forget", item, "--delete-file")["status"] == "deleted"
    assert not placed.exists()
    assert host.json("item-file", "list", "--target", movie) == []

    series, kept = _imported_file(host, "breaking")
    [stored] = host.json("item-file", "list", "--target", series)
    assert host.json("item-file", "forget", f"{series}/{stored['item']}")["status"] == "preserved"
    assert kept.is_file()
    assert host.json("item-file", "list", "--target", series) == []


def test_a_title_keeps_its_files_unless_removal_says_otherwise(host: Host) -> None:
    host.indexer()
    movie, kept = _imported_file(host, "blade")
    series, deleted = _imported_file(host, "breaking")
    assert kept.is_file()
    assert deleted.is_file()
    assert len(host.json("library", "media", movie)) == 1

    removed = host.json("library", "remove", movie)
    assert (removed["target"], removed["removed"]) == (movie, True)
    assert kept.is_file()
    assert host.cli("library", "show", movie).returncode == 1
    assert host.cli("library", "remove", movie).returncode == 1

    partly = host.cli("library", "bulk-remove", series, "movie/gone", "--delete-files")
    assert partly.returncode == 1
    answer = json.loads(partly.stdout)
    assert (answer["removed"], answer["failed"]) == (1, 1)
    assert partly.stderr.startswith("error: movie/gone: ")
    assert not deleted.exists()


def test_a_title_whose_files_cannot_be_deleted_stays_and_the_command_fails(host: Host) -> None:
    # The host answers 200 with removed: false, so only the command can say it failed.
    host.indexer()
    movie, kept = _imported_file(host, "blade")

    kept.parent.chmod(0o500)
    try:
        refused = host.cli("library", "remove", movie, "--delete-files")
    finally:
        kept.parent.chmod(0o700)

    assert refused.returncode == 1
    assert json.loads(refused.stdout)["removed"] is False
    assert refused.stderr.startswith(f"error: {movie}: ")
    assert kept.is_file()
    assert host.json("library", "show", movie)["title"] == "Blade Runner"


def test_the_other_removal_forms_carry_the_same_choice(host: Host) -> None:
    # The single form sends it as a query parameter and the bulk form in its body.
    host.indexer()
    movie, kept = _imported_file(host, "blade")
    series, deleted = _imported_file(host, "breaking")

    assert host.json("library", "bulk-remove", movie)["removed"] == 1
    assert kept.is_file()
    assert host.json("library", "remove", series, "--delete-files")["removed"] is True
    assert not deleted.exists()


def _followed(host: Host, removal: str) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while True:
        answer = host.cli("removal", "show", removal)
        shown = json.loads(answer.stdout)
        if shown["state"] == "finished":
            return {**shown, "code": answer.returncode, "said": answer.stderr}
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_a_removal_is_started_and_followed_to_each_title_s_outcome(host: Host) -> None:
    host.indexer()
    movie, kept = _imported_file(host, "blade")
    series, deleted = _imported_file(host, "breaking")

    started = host.json("removal", "start", series, "movie/gone", "--delete-files")
    assert (started["state"], started["total"], started["delete_files"]) == ("running", 2, True)
    partly = _followed(host, started["id"])
    assert (partly["removed"], partly["failed"], partly["code"]) == (1, 1, 1)
    assert partly["said"].startswith("error: movie/gone: ")
    assert not deleted.exists()

    clean = _followed(host, host.json("removal", "start", movie)["id"])
    assert (clean["removed"], clean["code"], clean["said"]) == (1, 0, "")
    assert kept.is_file()
    assert [row["id"] for row in host.json("removal", "list")] == [started["id"], clean["id"]]


def _size_row(host: Host, kind: str, definition: str) -> dict[str, Any]:
    return next(
        row
        for row in host.json("quality-size", "list")
        if (row["kind"], row["definition"]) == (kind, definition)
    )


def test_size_limits_are_read_edited_and_stored_from_a_file(host: Host, tmp_path: Path) -> None:
    rows = host.json("quality-size", "list")
    first, second = rows[0], rows[1]
    kind, definition = first["kind"], first["definition"]
    limit = {"kind": kind, "definition": definition, "minimum": 1.5, "maximum": 50.0}

    stored = host.json("quality-size", "set", "--file", "-", stdin=json.dumps([limit]))
    assert {row["definition"] for row in stored} >= {definition}
    row = _size_row(host, kind, definition)
    assert (row["minimum"], row["maximum"], row["configured"]) == (1.5, 50.0, True)
    assert _size_row(host, second["kind"], second["definition"]) == second

    # What list printed can be edited and handed back whole.
    edited = tmp_path / "sizes.json"
    edited.write_text(json.dumps([{**row, "minimum": 2.5}]), encoding="utf-8")
    host.json("quality-size", "set", "--file", str(edited))
    assert _size_row(host, kind, definition)["minimum"] == 2.5

    # One refused entry stores nothing, and the host says which field.
    mixed = [{**limit, "minimum": 9.5}, {"kind": kind, "definition": second["definition"]}]
    refused = host.cli("quality-size", "set", "--file", "-", stdin=json.dumps(mixed))
    assert refused.returncode == 1
    assert "minimum:" in refused.stderr
    assert _size_row(host, kind, definition)["minimum"] == 2.5

    broken = host.cli("quality-size", "set", "--file", "-", stdin="not json")
    assert broken.returncode == 1
    assert "- is not JSON" in broken.stderr
    absent = host.cli("quality-size", "set", "--file", str(tmp_path / "absent.json"))
    assert absent.returncode == 1
    assert "cannot read" in absent.stderr

    answer = host.json("quality-size", "reset", kind, definition)
    assert {row["definition"] for row in answer} >= {definition}
    assert _size_row(host, kind, definition) == first
    assert host.cli("quality-size", "reset", kind, "no-such-quality").returncode == 1

    host.json("quality-size", "set", "--file", "-", stdin=json.dumps([limit]))
    host.json("quality-size", "reset-all")
    assert _size_row(host, kind, definition) == first


def test_a_queue_entry_is_cleared_and_a_refusal_is_said(host: Host) -> None:
    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    scope = ("--target", target, "--item", items[0])

    entry = _grabbed(host, *scope)
    cleared = host.json("acquisition", "remove", entry["id"])
    assert (cleared["removed"], cleared["deleted_data"]) == (True, False)
    assert host.json("acquisition", "list") == []
    assert host.cli("acquisition", "remove", entry["id"]).returncode == 1

    entry = _grabbed(host, *scope)
    assert host.json("acquisition", "remove", entry["id"], "--delete-data")["deleted_data"] is True

    def refuse(_call: ScriptedCall) -> object:
        raise ActivationError("the client refused")

    entry = _grabbed(host, *scope)
    host.channel.scripts[("*", "remove")] = refuse
    refused = host.cli("acquisition", "remove", entry["id"])
    assert refused.returncode == 1
    assert json.loads(refused.stdout)["removed"] is True
    assert "the client refused" in refused.stderr


def _settled_organization(host: Host, identifier: str) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while True:
        shown = host.json("file-organization", "show", identifier)
        if shown["state"] in ("completed", "partial", "interrupted"):
            return shown
        assert time.monotonic() < deadline, shown
        time.sleep(0.05)


def test_what_needs_a_person_is_read_through_the_cli(host: Host) -> None:
    host.indexer()
    movie, items = host.add("movie", "tmdb", "78")
    series, _ = host.add("series", "tvdb", "81189")
    scope = ("--target", movie, "--item", items[0])

    overview = host.json("overview")
    assert (overview["targets"], overview["failed"]) == (2, 0)

    assert {row["target"] for row in host.json("wanted")["items"]} == {movie, series}
    only_movies = host.json("wanted", "--media-kind", "movie", "--missing-only")["items"]
    assert [row["target"] for row in only_movies] == [movie]
    first_page = host.json("wanted", "--page-size", "1")["items"]
    second_page = host.json("wanted", "--page-size", "1", "--page", "2")["items"]
    assert len(first_page) == len(second_page) == 1
    assert first_page != second_page

    entry = _grabbed(host, *scope)
    history = host.json("history", "--target", movie, "--state", "grabbed")["items"]
    assert [row["acquisition"] for row in history] == [entry["id"]]
    assert host.json("history", "--state", "failed")["items"] == []
    assert host.json("history", "--target", series)["items"] == []
    assert host.json("history", "--page-size", "1")["page_size"] == 1
    assert host.json("overview")["downloading"] == 1

    aired = "S01E01=2026-01-15"
    dated = host.json(
        "series",
        "add",
        "dated",
        "--title",
        "Dated",
        "--episode",
        "S01E01",
        "--episode-air-date",
        aired,
    )
    window = ("--start", "2026-01-01", "--end", "2026-01-31")
    entries = host.json("calendar", *window)["entries"]
    assert [row["target"] for row in entries] == [f"tv/{dated['key']}"]
    assert host.json("calendar", "--start", "2026-02-01", "--end", "2026-02-28")["entries"] == []
    assert host.json("calendar", *window, "--media-kind", "movie")["entries"] == []
    assert host.json("calendar", *window, "--monitored")["entries"] == entries
    assert host.json("calendar", *window, "--no-monitored")["entries"] == []
    assert host.cli("calendar", "--start", "soon", "--end", "2100-01-01").returncode == 1

    assert host.json("indexer-status") == []

    started = host.json("search", "start", *scope)
    assert _finished(host, started["id"])["state"] == "completed"
    second = host.json("search", "start", *scope)
    assert _finished(host, second["id"])["state"] == "completed"
    ours = host.json("search", "list", "--target", movie)
    assert {started["id"], second["id"]} <= {row["id"] for row in ours}
    assert [
        row["id"] for row in host.json("search", "list", "--target", movie, "--limit", "1")
    ] == [second["id"]]
    assert host.json("search", "list", "--target", series) == []
    both = host.json("search", "list", "--target", series, "--target", movie)
    assert {row["id"] for row in both} == {row["id"] for row in ours}


def test_what_people_read_most_is_shown_as_tables(host: Host) -> None:
    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    scope = ("--target", target, "--item", items[0])

    def shown(*arguments: str) -> list[str]:
        answered = host.cli(*arguments, "--output", "text")
        assert answered.returncode == 0, answered.stderr
        return answered.stdout.splitlines()

    assert shown("blocklist", "list") == ["Nothing to show."]
    header, wanted = shown("wanted")
    assert header.split() == ["TARGET", "ITEM", "LABEL", "NAME", "DATED", "REASON"]
    assert wanted.split()[:2] == [target, items[0]]
    header, title = shown("library", "list")
    assert header.startswith("TARGET ") and title.startswith(target)
    assert title.endswith("0 B")

    header, *rows = shown("release", "search", *scope)
    assert header.split()[:3] == ["ID", "ACCEPTED", "GRABBABLE"]
    # An id read off the table is one release grab takes.
    chosen = next(row.split()[0] for row in rows if row.split()[1:3] == ["yes", "yes"])
    entry = host.json("release", "grab", chosen)

    header, *queued = shown("queue")
    at = header.index("RELEASE")
    assert queued[0].split()[:3] == [entry["id"], "grabbed", target]
    assert queued[0][at:].startswith(entry["release"]["title"])
    assert any(entry["id"] in row for row in shown("history")[1:])
    health = shown("health")
    assert health[health.index("checks:") + 1].split()[:3] == ["STATUS", "STALE", "CHECK"]
    assert "running: no" in health
    assert shown("logs", "--page-size", "1")[0].split() == [
        "TIME",
        "LEVEL",
        "COMPONENT",
        "MESSAGE",
    ]
    assert f"target: {target}" in shown("library", "show", target)

    # A refusal does not depend on the format.
    refused = [
        host.cli("library", "show", "movie/gone", "-o", chosen) for chosen in ("json", "text")
    ]
    assert refused[0].returncode == refused[1].returncode == 1
    assert refused[0].stderr == refused[1].stderr
    assert refused[0].stdout == refused[1].stdout == ""


def test_an_entry_is_followed_until_it_settles(host: Host) -> None:
    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    scope = ("--target", target, "--item", items[0])

    def refuse(_call: ScriptedCall) -> object:
        raise ActivationError("the client refused")

    host.channel.scripts[("*", "add")] = refuse
    failed = json.loads(host.cli("acquisition", "start", *scope).stdout)
    watched = host.cli(*_BOUNDED_WATCH, failed["id"])
    assert watched.returncode == 1
    assert json.loads(watched.stdout)["state"] == "failed"
    assert "the client refused" in watched.stderr
    assert host.cli("acquisition", "watch", "no-such-entry").returncode == 1
    del host.channel.scripts[("*", "add")]

    entry = _grabbed(host, *scope)

    gave_up = host.cli("acquisition", "watch", entry["id"], "--timeout", "0")
    assert gave_up.returncode == 1
    assert json.loads(gave_up.stdout)["id"] == entry["id"]
    assert "still grabbed after 0 seconds" in gave_up.stderr
    for bad in (
        ("--interval", "0"),
        ("--interval", "nan"),
        ("--interval", "1e308"),
        ("--timeout", "inf"),
    ):
        assert host.cli("acquisition", "watch", entry["id"], *bad).returncode == 2

    watcher = host.follow(*_BOUNDED_WATCH, entry["id"])
    stdout = cast(IO[str], watcher.stdout)
    # Seen by the watcher before anything changes, so this waits on no clock of its own.
    assert json.loads(stdout.readline())["state"] == "grabbed"
    assert watcher.poll() is None
    host.json("acquisition", "import", entry["id"])
    rest, errors = watcher.communicate(timeout=60)
    assert watcher.returncode == 0, errors
    assert [json.loads(line)["state"] for line in rest.splitlines()] == ["imported"]

    settled = host.cli(*_BOUNDED_WATCH, entry["id"])
    assert settled.returncode == 0
    assert json.loads(settled.stdout)["state"] == "imported"


def test_a_watch_ends_when_its_entry_is_removed(host: Host) -> None:
    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    entry = _grabbed(host, "--target", target, "--item", items[0])

    watcher = host.follow(*_BOUNDED_WATCH, entry["id"])
    stdout = cast(IO[str], watcher.stdout)
    assert json.loads(stdout.readline())["state"] == "grabbed"
    host.json("acquisition", "remove", entry["id"])

    rest, errors = watcher.communicate(timeout=60)
    assert watcher.returncode == 1
    assert rest == ""
    assert errors.startswith("error: ")


def test_interrupting_a_command_exits_130_without_a_traceback(host: Host) -> None:
    host.indexer()
    target, items = host.add("movie", "tmdb", "78")
    entry = _grabbed(host, "--target", target, "--item", items[0])

    watcher = host.follow(*_BOUNDED_WATCH, entry["id"])
    assert json.loads(cast(IO[str], watcher.stdout).readline())["state"] == "grabbed"
    watcher.send_signal(signal.SIGINT)

    _rest, errors = watcher.communicate(timeout=60)
    assert watcher.returncode == 130
    assert errors == ""


def test_wanted_tells_a_missing_file_from_one_below_its_cutoff(host: Host) -> None:
    host.indexer()
    movie, _placed = _imported_file(host, "blade")
    series = _add_found(host, "breaking")["target"]
    ids = [
        row["id"] for row in host.json("quality-profile", "definitions") if row["domain"] == "video"
    ]
    groups = [word for identifier in ids for word in ("--group", identifier)]
    host.json("quality-profile", "add", "best", "--name", "Best", *groups, "--cutoff", ids[-1])
    host.json("quality-profile", "assign", "best", "--target", movie)

    assert {row["target"] for row in host.json("wanted")["items"]} == {movie, series}
    assert {row["target"] for row in host.json("wanted", "--missing-only")["items"]} == {series}
    assert {row["target"] for row in host.json("wanted", "--cutoff-unmet")["items"]} == {movie}
    assert {row["target"] for row in host.json("wanted", "--target", movie)["items"]} == {movie}
    counted = {row["target"]: row for row in host.json("wanted-titles")["items"]}
    assert (counted[movie]["cutoff_unmet"], counted[movie]["missing"]) == (1, 0)
    assert counted[series]["missing"] > 0


def test_files_a_person_reviewed_are_imported_through_the_cli(host: Host, tmp_path: Path) -> None:
    target = _add_found(host, "blade")["target"]
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv").write_bytes(b"film")

    scan = host.json("manual-import", "scan", str(incoming))
    assert scan["folder"] == str(incoming)
    found = scan["files"][0]
    assert found["match"] == "matched"
    assert host.json("item-file", "list", "--target", target) == []
    chosen = {"path": found["path"], "target": target, "item_keys": found["proposal"]["item_keys"]}
    selection = {"folder": str(incoming), "files": [chosen]}

    preview = host.json("manual-import", "preview", "--file", "-", stdin=json.dumps(selection))
    assert [row["status"] for row in preview] == ["ready"]
    assert host.json("item-file", "list", "--target", target) == []

    path = tmp_path / "selection.json"
    path.write_text(json.dumps(selection), encoding="utf-8")
    imported = host.json("manual-import", "run", "--file", str(path))
    assert imported["imported"] == 1
    stored = Path(host.json("item-file", "list", "--target", target)[0]["path"])
    assert stored.read_bytes() == b"film"
    assert host.json("manual-import", "run", "--file", str(path))["already_imported"] == 1

    (incoming / "Other.mkv").write_bytes(b"other")
    wrong = {"path": "Other.mkv", "target": target, "item_keys": ["no-such-item"]}
    partly = host.cli(
        "manual-import",
        "run",
        "--file",
        "-",
        stdin=json.dumps({"folder": str(incoming), "files": [wrong]}),
    )
    assert partly.returncode == 1
    assert json.loads(partly.stdout)["failed"] == 1
    assert partly.stderr.startswith("error: Other.mkv: ")


def test_an_audiobook_of_chapters_is_imported_through_the_cli(host: Host, tmp_path: Path) -> None:
    host.json("media-kind", "enable", "audiobook")
    root = host.json("root-folder", "list")[0]["path"]
    added = host.runtime.library_writes.add_audiobook(
        MetadataResult(
            MetadataKind.AUDIOBOOK,
            "Dune",
            (MetadataIdentifier("audible", "com:B002V1OF70"),),
            credits=(MetadataCredit("author", "Frank Herbert"),),
        ),
        owner="audiobook",
        provider_instance_key="audible",
        refreshed=datetime(2026, 1, 1, tzinfo=UTC),
        root_folder_key=root,
        profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
        path=f"{root}/Frank Herbert/Dune",
    )
    incoming = tmp_path / "incoming"
    (incoming / "Dune").mkdir(parents=True)
    for number in (1, 2):
        (incoming / "Dune" / f"0{number} - Dune.mp3").write_bytes(b"chapter")

    [unit] = host.json("manual-import", "scan", str(incoming))["files"]
    paths = [part["path"] for part in unit["parts"]]
    assert paths == ["Dune/01 - Dune.mp3", "Dune/02 - Dune.mp3"]
    chosen = {
        "path": paths[0],
        "paths": paths,
        "target": f"audiobook/{added.target.key}",
        "item_keys": ["default"],
    }
    selection = json.dumps({"folder": str(incoming), "files": [chosen]})

    [preview] = host.json("manual-import", "preview", "--file", "-", stdin=selection)
    assert len(preview["destinations"]) == 2
    [result] = host.json("manual-import", "run", "--file", "-", stdin=selection)["results"]
    assert result["destinations"] == preview["destinations"]
    assert [Path(path).read_bytes() for path in result["destinations"]] == [b"chapter"] * 2


def test_names_are_previewed_saved_and_applied_through_the_cli(host: Host) -> None:
    host.indexer()
    movie, placed = _imported_file(host, "blade")
    fields = next(row for row in host.json("naming", "show")["schemes"] if row["owner"] == "movie")
    assert "movie_file" in [field["key"] for field in fields["fields"]]
    new_name = ("--value", "movie_file={Movie Title} {Release Year}=renamed")

    # The first = splits the option, so a format can hold one.
    preview = host.json("naming", "preview", "movie", *new_name)
    assert "=renamed" in json.dumps(preview)
    unchanged = host.json("file-organization", "preview", movie)
    assert [row["status"] for row in unchanged["entries"]] == ["unchanged"]

    host.json("naming", "set", "movie", *new_name)
    assert host.cli("naming", "set", "movie", "--value", "no-separator").returncode == 1
    assert host.cli("naming", "set", "movie", "--value", "no_such_field=x").returncode == 1
    assert host.cli("naming", "set", "nobody", *new_name).returncode == 1
    saved = next(row for row in host.json("naming", "show")["schemes"] if row["owner"] == "movie")
    assert "=renamed" in json.dumps(saved)

    proposal = host.json("file-organization", "preview", movie)
    entry = proposal["entries"][0]
    assert entry["status"] == "ready"
    assert entry["destination"].endswith("=renamed.mkv")
    assert placed.is_file()
    listed = host.json("file-organization", "list", movie, "--limit", "1")["operations"]
    assert [row["id"] for row in listed] == [proposal["id"]]
    assert host.json("file-organization", "list", "movie/other")["operations"] == []

    host.json("file-organization", "apply", proposal["id"], "--entry", entry["id"])
    finished = _settled_organization(host, proposal["id"])
    assert finished["state"] == "completed"
    assert not placed.exists()
    assert Path(entry["destination"]).is_file()
    # Nothing failed, so there is nothing to try again; the host says so.
    refused = host.cli("file-organization", "retry", proposal["id"])
    assert refused.returncode == 1
    assert "HTTP" not in refused.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores the mode this relies on")
def test_a_failed_move_is_tried_again_through_the_cli(host: Host) -> None:
    host.indexer()
    movie, placed = _imported_file(host, "blade")
    host.json("naming", "set", "movie", "--value", "movie_file={Movie Title} {Release Year} again")
    proposal = host.json("file-organization", "preview", movie)
    entry = proposal["entries"][0]

    placed.parent.chmod(0o500)
    try:
        host.json("file-organization", "apply", proposal["id"], "--entry", entry["id"])
        failed = _settled_organization(host, proposal["id"])
    finally:
        placed.parent.chmod(0o700)
    assert [row["status"] for row in failed["entries"]] == ["failed"]

    host.json("file-organization", "retry", proposal["id"])
    assert _settled_organization(host, proposal["id"])["state"] == "completed"
    assert Path(entry["destination"]).is_file()


def test_what_nobody_watched_is_reviewed_through_the_cli(host: Host) -> None:
    target = _add_found(host, "blade")["target"]
    server = json.dumps({"base_url": "http://127.0.0.1:1", "api_key": "private"})
    host.json(
        "media-server",
        "add",
        "jellyfin",
        "--plugin",
        "org.solarr.jellyfin",
        "--config-file",
        "-",
        stdin=server,
    )
    now = datetime.now(UTC).replace(microsecond=0)
    snapshot = ActivitySnapshot(
        now,
        ("user",),
        (
            ActivityTarget(
                "remote-movie",
                "movie",
                (MetadataIdentifier("tmdb", "78"),),
                (ActivityItem("remote-file", (), False, now - timedelta(days=90)),),
                False,
                now - timedelta(days=90),
            ),
        ),
    )

    def answer(_call: ScriptedCall) -> ActivitySnapshot:
        return snapshot

    host.channel.scripts[("jellyfin", "snapshot")] = answer
    started = host.json("cleanup", "start", "--instance", "jellyfin", "--age-days", "61")
    assert started["age_days"] == 61
    deadline = time.monotonic() + 30
    while host.json("cleanup", "show", started["id"])["state"] != "completed":
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert [row["id"] for row in host.json("cleanup", "scans")["scans"]] == [started["id"]]
    assert host.cli("cleanup", "show", "no-such-scan").returncode == 1
    assert host.cli("cleanup", "start", "--instance", "no-such-server").returncode == 1

    def rows(*filters: str) -> list[dict[str, Any]]:
        return host.json("cleanup", "candidates", started["id"], "--status", "all", *filters)[
            "items"
        ]

    status = rows()[0]["status"]
    assert status != "excluded"
    assert rows("--preset", "series") == []
    assert rows("--limit", "1", "--offset", "1") == []
    assert len(rows("--sort", "title", "--direction", "desc", "--preset", "movies")) == 1

    owner, _, key = target.partition("/")
    excluded = host.json("cleanup", "exclude", target)
    assert (excluded["target"], excluded["excluded"]) == ({"owner": owner, "key": key}, True)
    assert rows()[0]["status"] == "excluded"
    assert host.json("cleanup", "include", target)["excluded"] is False
    assert rows()[0]["status"] == status
    assert host.cli("cleanup", "exclude", "movie/a/b").returncode == 1

    # Ordered by what was asked, so a second title shows the two options arrive.
    _add_found(host, "breaking")
    again = host.json("cleanup", "start", "--instance", "jellyfin")
    deadline = time.monotonic() + 30
    while host.json("cleanup", "show", again["id"])["state"] != "completed":
        assert time.monotonic() < deadline
        time.sleep(0.05)
    listing = ("cleanup", "candidates", again["id"], "--status", "all", "--sort", "title")
    forward = [row["title"] for row in host.json(*listing, "--direction", "asc")["items"]]
    backward = [row["title"] for row in host.json(*listing, "--direction", "desc")["items"]]
    assert forward == ["Blade Runner", "Breaking Bad"]
    assert backward == forward[::-1]
    assert host.cli("cleanup", "candidates", again["id"], "--sort", "nope").returncode == 1


def test_upstream_formats_are_translated_stored_and_written_back(
    host: Host, tmp_path: Path
) -> None:
    document = {
        "name": "HEVC",
        "specifications": [
            {
                "name": "x265",
                "implementation": "ReleaseTitleSpecification",
                "negate": False,
                "required": True,
                "fields": [{"name": "value", "value": "x265"}],
            }
        ],
    }
    documents = json.dumps([document])

    translated = host.json("custom-format", "translate", "radarr", "--file", "-", stdin=documents)
    assert [row["name"] for row in translated["formats"]] == ["HEVC"]
    assert host.json("custom-format", "list") == []

    path = tmp_path / "formats.json"
    path.write_text(documents, encoding="utf-8")
    stored = host.json("custom-format", "import", "radarr", "--file", str(path))
    assert stored["stored"] == 1
    key = stored["formats"][0]["key"]
    assert [row["key"] for row in host.json("custom-format", "list")] == [key]

    # Refused one by one: already stored without --replace, and the command says so.
    again = host.cli("custom-format", "import", "radarr", "--file", str(path))
    assert again.returncode == 1
    assert json.loads(again.stdout)["refused"] == 1
    assert "HEVC: already-stored" in again.stderr
    replaced = host.json("custom-format", "import", "radarr", "--file", str(path), "--replace")
    assert replaced["formats"][0]["replaced"] is True

    # A format that lost a condition is stored switched off, which is not a refusal.
    lost = {"name": "x", "implementation": "NoSuchSpecification"}
    lossy = dict(document, name="Partly", specifications=[*document["specifications"], lost])
    weaker = host.json(
        "custom-format", "import", "radarr", "--file", "-", stdin=json.dumps([lossy])
    )
    assert (weaker["stored"], weaker["disabled"]) == (1, 1)

    assert host.cli("custom-format", "import", "nowhere", "--file", str(path)).returncode == 1
    path.write_text("{}", encoding="utf-8")
    assert host.cli("custom-format", "import", "radarr", "--file", str(path)).returncode == 1

    everything = host.json("custom-format", "export", "radarr")
    assert len(everything["formats"]) == 2
    one = host.json("custom-format", "export", "radarr", "--key", key)
    assert [row["document"]["name"] for row in one["formats"]] == ["HEVC"]
    assert host.cli("custom-format", "export", "radarr", "--key", "no-such").returncode == 1
    # What export wrote is what translate reads.
    back = json.dumps([row["document"] for row in one["formats"]])
    assert host.json("custom-format", "translate", "radarr", "--file", "-", stdin=back)["formats"]


@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        (
            "rss-sync",
            ("--no-enabled", "--interval-minutes", "30"),
            {"enabled": False, "interval_minutes": 30},
        ),
        (
            "search-sweep",
            ("--no-enabled", "--interval-hours", "12", "--budget", "7"),
            {"enabled": False, "interval_hours": 12, "budget": 7},
        ),
        (
            "stalled-downloads",
            ("--enabled", "--timeout-minutes", "45"),
            {"enabled": True, "timeout_minutes": 45},
        ),
        ("completed-downloads", ("--remove",), {"remove": True}),
        (
            "extra-files",
            ("--import-extra-files", "--extensions", "srt, ass"),
            {"import_extra_files": True, "extensions": "srt, ass"},
        ),
        (
            "season-packs",
            ("--upgrade", "threshold", "--threshold", "60"),
            {"upgrade": "threshold", "threshold": 60},
        ),
        ("media-analysis", ("--no-enabled",), {"enabled": False}),
    ],
)
def test_a_setting_is_saved_whole_and_read_back(
    host: Host, name: str, arguments: tuple[str, ...], expected: dict[str, object]
) -> None:
    before = host.json("settings", name)
    assert {field: before[field] for field in expected} != expected

    answered = host.json("settings", f"set-{name}", *arguments)

    assert {field: answered[field] for field in expected} == expected
    stored = host.json("settings", name)
    assert {field: stored[field] for field in expected} == expected
    # The host reads every field, so naming only some is a usage mistake here.
    assert host.cli("settings", f"set-{name}").returncode == 2


def test_updates_are_read_and_the_check_is_turned_off(host: Host) -> None:
    updates = host.json("updates")
    assert updates["current_version"] == __version__
    # The test host's release list is empty, which is a failed check.
    assert (updates["status"], updates["failed"]) == ("unknown", True)

    assert host.json("settings", "update-check") == {"enabled": True}
    assert host.json("settings", "set-update-check", "--no-enabled") == {"enabled": False}
    assert host.json("updates")["status"] == "off"


def test_health_runs_and_logging_is_read_set_and_printed(host: Host) -> None:
    assert "checks" in host.json("diagnostics", "run-health")

    logging_state = host.json("diagnostics", "logging")
    assert logging_state["level"] == "info"
    assert [row["name"] for row in logging_state["files"]] == ["solarr.txt"]
    assert host.json("diagnostics", "set-logging", "debug")["level"] == "debug"
    assert host.json("diagnostics", "logging")["level"] == "debug"
    refused = host.cli("diagnostics", "set-logging", "trace")
    assert refused.returncode == 1
    assert "level:" in refused.stderr

    # The file itself, as text a person can read or grep; not a JSON string of it.
    printed = host.cli("diagnostics", "log-file", "solarr.txt")
    assert printed.returncode == 0, printed.stderr
    assert "|Info|" in printed.stdout
    for chosen in ("json", "text"):
        same = host.cli("diagnostics", "log-file", "solarr.txt", "-o", chosen).stdout
        assert same.startswith(printed.stdout)
    assert not printed.stdout.startswith('"')
    assert API_KEY not in printed.stdout
    reader, writer = os.pipe()
    os.close(reader)
    gone = host.follow("diagnostics", "log-file", "solarr.txt", stdout=writer)
    os.close(writer)
    _nothing, errors = gone.communicate(timeout=60)
    assert gone.returncode == 141
    assert errors == ""
    missing = host.cli("diagnostics", "log-file", "library.db")
    assert missing.returncode == 1
    assert missing.stdout == ""


def test_plugin_instances_of_every_kind_are_managed_without_secrets_on_the_command_line(
    host: Host, tmp_path: Path
) -> None:
    configuration = {"url": "https://example.test", "surface": "radarr", "secret": "private"}
    stored_as = ("--plugin", "org.solarr.webhook")
    assert "org.solarr.webhook" in [
        row["plugin_id"] for row in host.json("plugin", "--kind", "notifier")
    ]

    created = host.json(
        "notifier",
        "add",
        "web",
        *stored_as,
        "--name",
        "Web",
        "--config-file",
        "-",
        "--event",
        "download.imported",
        stdin=json.dumps(configuration),
    )
    assert created["notification_events"] == ["download.imported"]
    assert created["configuration"]["url"] == "https://example.test"
    assert created["configuration"]["secret"] == "********"
    assert [row["key"] for row in host.json("notifier", "list")] == ["web"]
    assert host.json("notifier", "show", "web")["name"] == "Web"

    path = tmp_path / "notifier.json"
    path.write_text(
        json.dumps({"url": "https://example.test/old", "surface": "radarr"}), encoding="utf-8"
    )

    # An update loses nothing it does not name, and may state a disabled one's return.
    host.json("notifier", "update", "web", *stored_as, "--disabled", "--config-file", str(path))
    still = host.json("notifier", "show", "web")
    assert (still["enabled"], still["name"]) == (False, "Web")
    kept_off = host.json("notifier", "update", "web", *stored_as, "--config-file", str(path))
    assert (kept_off["enabled"], kept_off["name"]) == (False, "Web")
    back_on = host.json(
        "notifier", "update", "web", *stored_as, "--enabled", "--config-file", str(path)
    )
    assert back_on["enabled"] is True
    silent = host.json(
        "notifier", "update", "web", *stored_as, "--no-events", "--config-file", str(path)
    )
    assert silent["notification_events"] == []
    chosen = host.json(
        "notifier",
        "update",
        "web",
        *stored_as,
        "--event",
        "download.imported",
        "--config-file",
        "-",
        stdin=json.dumps(configuration),
    )
    assert chosen["notification_events"] == ["download.imported"]

    updated = host.json(
        "notifier",
        "update",
        "web",
        *stored_as,
        "--name",
        "Web",
        "--config-file",
        str(path),
        "--set",
        "url=https://example.test/new",
        "--keep-secret",
        "secret",
    )
    assert updated["configuration"]["url"] == "https://example.test/new"
    assert updated["configuration"]["secret"] == "********"
    assert updated["notification_events"] == ["download.imported"]
    forgot = host.json(
        "notifier", "update", "web", *stored_as, "--name", "Web", "--config-file", str(path)
    )
    assert forgot["configuration"].get("secret") in (None, "")

    assert host.json("notifier", "remove", "web")["removed"] is True
    assert host.cli("notifier", "show", "web").returncode == 1

    # A broken file is refused without repeating what it holds.
    broken = host.cli(
        "notifier", "add", "web", *stored_as, "--config-file", "-", stdin="secret-value here"
    )
    assert broken.returncode == 1
    assert "secret-value" not in broken.stderr
    listed = host.cli("notifier", "add", "web", *stored_as, "--config-file", "-", stdin="[1]")
    assert listed.returncode == 1
    assert "JSON object" in listed.stderr

    provider = host.json(
        "metadata-provider", "add", "second", "--plugin", "test.controlled-metadata"
    )
    assert provider["plugin_id"] == "test.controlled-metadata"
    assert {row["key"] for row in host.json("metadata-provider", "list")} == {
        "controlled",
        "second",
    }
    disabled = host.json(
        "metadata-provider",
        "update",
        "second",
        "--plugin",
        "test.controlled-metadata",
        "--disabled",
    )
    assert disabled["enabled"] is False
    assert host.json("metadata-provider", "remove", "second")["removed"] is True

    assert host.json("media-server", "list") == []
    assert host.cli("media-server", "show", "none").returncode == 1

    # Only an indexer has tags, and an update that names none keeps them.
    tag = host.json("tag", "add", "only")["id"]
    indexer = (
        "--plugin",
        "example.pipeline.indexer",
        "--config-file",
        "-",
    )
    settings = json.dumps({"endpoint": "http://controlled.invalid", "protocol": "torrent"})
    tagged = host.json("indexer", "add", "tagged", *indexer, "--tag-id", str(tag), stdin=settings)
    assert tagged["tag_ids"] == [tag]
    kept = host.json("indexer", "update", "tagged", *indexer, stdin=settings)
    assert kept["tag_ids"] == [tag]
    host.json("indexer", "update", "tagged", *indexer, "--no-tags", stdin=settings)
    assert host.json("indexer", "show", "tagged")["tag_ids"] == []
    host.json("indexer", "update", "tagged", *indexer, "--tag-id", str(tag), stdin=settings)
    assert host.json("indexer", "show", "tagged")["tag_ids"] == [tag]

    both = host.cli("indexer", "update", "tagged", *indexer, "--enabled", "--disabled")
    assert both.returncode == 2

    # Nothing states where an instance came from, so an update must leave that alone.
    host.api.post(
        "/api/v1/indexers",
        json={
            "key": "synced",
            "name": "Synced",
            "plugin_id": "example.pipeline.indexer",
            "configuration": json.loads(settings),
            "provenance": "radarr:12",
        },
    ).raise_for_status()
    updated = host.json("indexer", "update", "synced", *indexer, stdin=settings)
    assert updated["provenance"] == "radarr:12"


def test_an_instance_test_that_failed_fails_the_command(host: Host) -> None:
    def refuse(_call: ScriptedCall) -> object:
        raise ActivationError("the service refused")

    host.channel.scripts[("*", "probe")] = refuse
    failed = host.cli("metadata-provider", "test", "any", "--plugin", "test.controlled-metadata")
    assert failed.returncode == 1
    assert json.loads(failed.stdout)["ok"] is False
    assert "the service refused" in failed.stderr

    del host.channel.scripts[("*", "probe")]
    plugin = ("--plugin", "test.controlled-metadata")
    assert host.json("metadata-provider", "test", "any", *plugin)["ok"] is True

    # --keep-secret reads a stored instance, so what reaches the service is the stored secret.
    headers: list[str] = []

    class Service(QuietHandler):
        def do_GET(self) -> None:
            headers.extend(self.headers.values())
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

    jellyfin = ("--plugin", "org.solarr.jellyfin", "--config-file", "-")
    with serve(Service) as url:
        stored = json.dumps({"base_url": url, "api_key": "private"})
        host.json("media-server", "add", "jf", *jellyfin, stdin=stored)
        partial = json.dumps({"base_url": url})

        assert host.cli("media-server", "test", "jf", *jellyfin, stdin=partial).returncode == 1
        headers.clear()
        keep = ("--keep-secret", "api_key")
        host.cli("media-server", "test", "jf", *jellyfin, *keep, stdin=partial)
        assert any("private" in value for value in headers)

        unknown = host.cli("media-server", "test", "nobody", *jellyfin, *keep, stdin=partial)
    assert unknown.returncode == 1
    assert "nobody" in unknown.stderr


def test_a_malformed_title_is_refused_before_any_request(
    cli_process: CliProcess, subtests: pytest.Subtests
) -> None:
    requests: list[str] = []

    class Recorder(QuietHandler):
        @override
        def parse_request(self) -> bool:
            if not super().parse_request():
                return False
            requests.append(self.requestline)
            return True

        def do_GET(self) -> None:
            self.send_error(404)

    with serve(Recorder) as url:
        environment = {**os.environ, "SOLARR_URL": url, "SOLARR_API_KEY": API_KEY}
        for value in ("no-separator", "/key", "movie/", " /key", "movie/key/tags"):
            with subtests.test(value=value):
                refused = cli_process.run("library", "show", value, environment=environment)
                assert refused.returncode == 1
                assert "expected OWNER/KEY" in refused.stderr
                assert requests == []

        # A valid title must reach the same recorder.
        cli_process.run("library", "show", "movie/key", environment=environment)
        assert len(requests) == 1
        assert requests[0].startswith("GET /api/v1/library/movie/key ")


@pytest.mark.parametrize(
    "command",
    [
        ("metadata", "search", "x"),
        ("library", "list"),
        ("library", "show", MOVIE),
        ("library", "resolve", "--media-kind", "movie", "--namespace", "tmdb", "--value", "78"),
        ("library", "refresh", MOVIE),
        ("library", "remove", MOVIE),
        ("library", "bulk-remove", MOVIE),
        ("removal", "start", MOVIE),
        ("removal", "list"),
        ("library", "clear-tags", MOVIE),
        ("tag", "list"),
        ("tag", "add", "x"),
        ("quality-size", "list"),
        ("quality-size", "set", "--file", "-"),
        ("quality-size", "reset-all"),
        ("acquisition", "remove", "1"),
        ("acquisition", "watch", "1"),
        ("overview",),
        ("wanted",),
        ("history",),
        ("calendar", "--start", "2026-01-01", "--end", "2026-01-02"),
        ("indexer-status",),
        ("search", "list"),
        ("manual-import", "scan", "/x"),
        ("file-organization", "preview", MOVIE),
        ("naming", "show"),
        ("cleanup", "scans"),
        ("custom-format", "export", "radarr"),
        ("settings", "rss-sync"),
        ("diagnostics", "logging"),
        ("notifier", "list"),
        ("metadata-provider", "list"),
        ("media-server", "list"),
        ("blocklist", "list"),
        ("blocklist", "add", "1"),
        ("blocklist", "remove", "1"),
        ("blocklist", "unblock", "1"),
        ("acquisition", "retry", "1"),
        ("acquisition", "download", "1"),
        ("acquisition", "reconcile"),
        ("queue",),
        ("health",),
        ("status",),
        ("logs",),
        ("release", "search", "--target", MOVIE, "--item", "default"),
        ("release", "grab", "candidate-1"),
        ("search", "start", "--target", MOVIE, "--item", "default"),
        ("search", "show", "1"),
        ("search", "cancel", "1"),
        ("custom-format", "test", "Blade.Runner.1982.1080p.WEB-DL.x264-GRP"),
    ],
)
def test_operating_commands_are_refused_offline_before_touching_the_database(
    tmp_path: Path, command: tuple[str, ...]
) -> None:
    database = tmp_path / "library.db"

    refused = run_cli("--database", str(database), *command)

    assert refused.returncode == 1
    assert "needs a running host" in refused.stderr
    assert not database.exists()


def test_library_resolve_reports_unheld_and_held_targets(host: Host) -> None:
    before = host.json(
        "library",
        "resolve",
        "--media-kind",
        "movie",
        "--namespace",
        "tmdb",
        "--value",
        "78",
        "--output",
        "json",
    )
    assert before == {
        "target": None,
        "native": {"namespace": "tmdb", "value": "78"},
        "addable": True,
        "unavailable_reason": None,
        "refused_parts": [],
    }

    target, _ = host.add("movie", "tmdb", "78")
    after = host.json(
        "library",
        "resolve",
        "--media-kind",
        "movie",
        "--namespace",
        "tmdb",
        "--value",
        "78",
        "--output",
        "json",
    )
    assert after == {
        "target": target,
        "native": {"namespace": "tmdb", "value": "78"},
        "addable": True,
        "unavailable_reason": None,
        "refused_parts": [],
    }


def test_a_movie_update_keeps_the_availability_no_flag_states(host: Host) -> None:
    movie, _ = host.add("movie", "tmdb", "78")
    stages = host.json("library", "show", movie)["availability"]["stages"]
    chosen = next(stage for stage in reversed(stages) if stage != "released")
    host.json("library", "availability", movie, chosen)

    host.json("movie", "update", movie.split("/")[1], "--title", "Renamed")

    shown = host.json("library", "show", movie)
    assert shown["title"] == "Renamed"
    assert shown["availability"]["minimum"] == chosen


def test_a_series_numbering_is_set_reviewed_and_kept_through_the_cli(host: Host) -> None:
    series, _ = host.add("series", "tvdb", "81189")

    def current() -> str:
        return str(host.json("library", "show", series)["numbering"]["current"])

    assert current() == "standard"
    assert host.json("library", "numbering", series, "anime")["numbering"]["current"] == "anime"
    assert host.cli("library", "numbering", series, "weekly").returncode == 1
    assert current() == "anime"

    host.json("library", "bulk-edit", "--target", series, "--numbering", "daily")
    assert current() == "daily"
    # Its metadata names no genre, so there is nothing to review.
    assert host.json("library", "list", "--numbering-suggested")["items"] == []

    # A full update that names no numbering leaves the choice alone.
    host.json("series", "update", series.split("/")[1], "--title", "Renamed", "--episode", "S01E01")
    assert host.json("library", "show", series)["title"] == "Renamed"
    assert current() == "daily"


def test_a_series_update_changes_only_the_monitoring_it_states(host: Host) -> None:
    title = ("--title", "Show")
    episodes = ("--episode", "S01E01", "--episode", "S01E02", "--episode", "S01E03")
    host.json("series", "add", "show", *title, *episodes, "--unmonitored-episode", "S01E02")

    def monitored() -> dict[str, bool]:
        shown = host.json("series", "show", "show")
        return {episode["key"]: episode["monitored"] for episode in shown["episodes"]}

    assert monitored() == {"s01e01": True, "s01e02": False, "s01e03": True}

    host.json("series", "update", "show", *title, *episodes, "--unmonitored-episode", "S01E03")

    assert monitored() == {"s01e01": True, "s01e02": False, "s01e03": False}


def test_cli_quality_profile_audiobook_domain_round_trip(host: Host) -> None:
    video_default = host.json(
        "quality-profile", "add", "video-cli", "--name", "Video CLI", "--group", "bluray-1080p"
    )
    assert video_default["domain"] == "video"

    created = host.json(
        "quality-profile",
        "add",
        "audio-cli",
        "--name",
        "Audio CLI",
        "--domain",
        "audiobook",
        "--group",
        "m4b-standard",
        "--group",
        "m4b-high",
    )
    assert created["domain"] == "audiobook"

    updated = host.json(
        "quality-profile",
        "update",
        "audio-cli",
        "--name",
        "Audio CLI Updated",
        "--group",
        "m4b-high",
        "--group",
        "flac",
    )
    assert updated["domain"] == "audiobook"
    assert updated["name"] == "Audio CLI Updated"

    mismatched = host.cli(
        "quality-profile",
        "update",
        "audio-cli",
        "--name",
        "Audio CLI Bad",
        "--domain",
        "video",
        "--group",
        "bluray-1080p",
    )
    assert mismatched.returncode == 1


def test_a_requester_is_set_up_and_followed_through_the_cli(host: Host) -> None:
    root = host.api.get("/api/v1/root-folders").json()[0]["path"]

    # Requests start off: listing and defaults still work for the API key; adding a Requester refuses.
    assert host.json("request", "list") == []
    initial_defaults = host.json("request", "defaults")
    assert [(entry["kind"], entry["set_up"]) for entry in initial_defaults] == [
        ("movie", False),
        ("series", False),
    ]

    host.json("user", "add", "ada", "--role", "admin", "--password-stdin", stdin="correct horse\n")
    off_user = host.cli(
        "user", "add", "sam", "--role", "requester", "--password-stdin", stdin="correct horse\n"
    )
    assert off_user.returncode == 1
    assert "Requests are switched off." in off_user.stderr

    assert host.json("request", "enable") == {"enabled": True}

    refused = host.cli(
        "user",
        "add",
        "eve",
        "--role",
        "viewer",
        "--password-stdin",
        "--request",
        "movie=1",
        stdin="correct horse\n",
    )
    assert refused.returncode == 1
    assert [user["username"] for user in host.json("user", "list")] == ["ada"]

    added = host.json(
        "user",
        "add",
        "sam",
        "--role",
        "requester",
        "--password-stdin",
        "--request",
        "movie=2",
        "--request",
        "series=off",
        "--request",
        "audiobook=unlimited",
        stdin="correct horse\n",
    )
    # Audiobooks are off on this host, so their allowance is kept but not listed.
    assert added["uses_default_requests"] is False
    assert added["requests"] == [
        {"kind": "movie", "allowed": True, "weekly_limit": 2, "inherited": False},
        {"kind": "series", "allowed": False, "weekly_limit": 3, "inherited": False},
    ]
    changed = host.json("user", "set-requests", "SAM", "series=4", "movie=off")
    assert changed["requests"] == [
        # Off keeps the limit, for when the type is ticked again.
        {"kind": "movie", "allowed": False, "weekly_limit": 2, "inherited": False},
        {"kind": "series", "allowed": True, "weekly_limit": 4, "inherited": False},
    ]
    table = host.cli("user", "list", "--output", "text")
    assert "movie off, series 4" in table.stdout, table.stderr
    for wrong in ("movie", "movie=0", "movie=many", "=3"):
        assert host.cli("user", "set-requests", "sam", wrong).returncode == 1, wrong

    # Host-wide default limits, per-user reset, and bulk requester updates over HTTP.
    host.json(
        "user", "add", "kim", "--role", "requester", "--password-stdin", stdin="correct horse\n"
    )
    updated_defaults = host.json("request", "default-limits", "movie=9", "series=unlimited")
    assert {entry["kind"]: entry["new_requester"] for entry in updated_defaults} == {
        "movie": {"allowed": True, "weekly_limit": 9},
        "series": {"allowed": True, "weekly_limit": None},
    }
    bulk = host.json("user", "bulk-requests", "--user", "sam", "--user", "kim", "movie=4")
    assert [entry["requests"][0] for entry in bulk] == [
        {"kind": "movie", "allowed": True, "weekly_limit": 4, "inherited": False},
        {"kind": "movie", "allowed": True, "weekly_limit": 4, "inherited": False},
    ]
    reset_sam = host.json("user", "set-requests", "sam", "--use-defaults")
    assert reset_sam["uses_default_requests"] is True
    assert reset_sam["requests"] == [
        {"kind": "movie", "allowed": True, "weekly_limit": 9, "inherited": True},
        {"kind": "series", "allowed": True, "weekly_limit": None, "inherited": True},
    ]
    # Restore built-in default movie limit before downstream assertions below.
    host.json("request", "default-limits", "movie=5", "series=3")

    unset = host.json("request", "defaults")
    assert [(entry["kind"], entry["set_up"]) for entry in unset] == [
        ("movie", False),
        ("series", False),
    ]
    half = host.cli("request", "defaults", "movie", "--profile", "hd")
    assert half.returncode == 1
    saved = host.json("request", "defaults", "movie", "--root-folder", root, "--profile", "hd")
    assert saved[0] == {
        "kind": "movie",
        "root_folder_key": root,
        "profile_key": "hd",
        "set_up": True,
        "new_requester": {"allowed": True, "weekly_limit": 5},
        "variants": [],
    }
    assert host.json("request", "defaults") == saved

    def anime(*arguments: str) -> object:
        listed = host.json("request", "defaults", *arguments)
        return next(entry for entry in listed if entry["kind"] == "series")["variants"]

    def of_anime(folder: str | None, profile: str | None) -> list[dict[str, str | None]]:
        return [{"variant": "anime", "root_folder_key": folder, "profile_key": profile}]

    def text() -> list[list[str]]:
        answer = host.cli("request", "defaults", "--output", "text")
        assert answer.returncode == 0, answer.stderr
        return [line.split() for line in answer.stdout.splitlines()]

    one = anime("series", "--variant", "anime", "--profile", "hd")
    assert one == of_anime(None, "hd")
    same = ["same", "as", "series"]
    assert text() == [
        ["KIND", "VARIANT", "ROOT_FOLDER_KEY", "PROFILE_KEY", "SET_UP", "NEW_REQUESTER"],
        ["movie", "-", root, "hd", "yes", "5"],
        ["series", "-", "-", "-", "no", "3"],
        ["series", "anime", *same, "hd", "-", "-"],
    ]
    # A choice left out keeps what is stored.
    both = of_anime(root, "hd")
    assert anime("series", "--variant", "anime", "--root-folder", root) == both
    assert anime() == both

    for refused in (
        ("series", "--variant", "anime"),
        ("series", "--variant", "anime", "--clear", "--profile", "hd"),
        ("series", "--clear"),
        ("--variant", "anime", "--clear"),
        ("movie", "--variant", "anime", "--profile", "hd"),
        ("movie", "--variant", "anime", "--clear"),
    ):
        assert host.cli("request", "defaults", *refused).returncode == 1, refused
    assert anime() == both

    assert anime("series", "--variant", "anime", "--clear") == of_anime(None, None)
    assert text()[-1] == ["series", "anime", *same, *same, "-", "-"]
    assert host.json("request", "list") == []

    assert host.json("request", "disable") == {"enabled": False}
    assert host.json("request", "list") == []
    assert host.json("request", "defaults") == saved


def test_user_external_auth_cli_and_offline_behavior(
    tmp_path: Path, cli_process: CliProcess
) -> None:
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from typing import override

    from solarr.builtins.jellyfin import definition as jellyfin_definition
    from solarr.plugins.channel import InProcessPluginChannel
    from solarr.plugins.registry import HostPlugins, PluginRegistry

    class Handler(BaseHTTPRequestHandler):
        @override
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/Users":
                data = json.dumps(
                    [
                        {"Id": "jf-alice", "Name": "Alice", "Policy": {"IsDisabled": False}},
                        {"Id": "jf-bob", "Name": "Bob", "Policy": {"IsDisabled": False}},
                    ]
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self.send_response(404)
            self.end_headers()

    jellyfin = HTTPServer(("127.0.0.1", 0), Handler)
    jf_thread = Thread(target=jellyfin.serve_forever, daemon=True)
    jf_thread.start()
    database = tmp_path / "library.db"
    app = create_app(
        database,
        API_KEY,
        plugins=HostPlugins(
            media_servers=PluginRegistry(
                {jellyfin_definition.manifest.plugin_id: jellyfin_definition}, ()
            ),
            channel=InProcessPluginChannel(),
        ),
        scheduled_tasks=False,
    )
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_config=None, access_log=False)
    )
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        assert time.monotonic() < deadline and thread.is_alive()
        time.sleep(0.01)
    try:
        port = server.servers[0].sockets[0].getsockname()[1]
        env = {
            **os.environ,
            "SOLARR_URL": f"http://127.0.0.1:{port}",
            "SOLARR_API_KEY": API_KEY,
        }
        with httpx2.Client(base_url=env["SOLARR_URL"], headers={"X-Api-Key": API_KEY}) as api:
            api.post(
                "/api/v1/users",
                json={"username": "admin", "password": "correct horse", "role": "admin"},
            ).raise_for_status()
            api.post(
                "/api/v1/media-servers",
                json={
                    "key": "jf",
                    "name": "Home Jellyfin",
                    "plugin_id": jellyfin_definition.manifest.plugin_id,
                    "configuration": {
                        "base_url": f"http://127.0.0.1:{jellyfin.server_port}",
                        "api_key": "admin-key",
                    },
                    "enabled": True,
                },
            ).raise_for_status()

        # external-sign-in defaults on and flips off/on.
        assert json.loads(cli_process.run("user", "external-sign-in", environment=env).stdout) == {
            "auto_create": True
        }
        assert json.loads(
            cli_process.run("user", "external-sign-in", "off", environment=env).stdout
        ) == {"auto_create": False}

        # import-list chains directly into import (sole enabled auth server needs no --server).
        listed = json.loads(cli_process.run("user", "import-list", environment=env).stdout)
        alice_id = next(item["id"] for item in listed if item["username"] == "Alice")
        imported = json.loads(
            cli_process.run("user", "import", alice_id, "--role", "viewer", environment=env).stdout
        )
        assert imported[0]["username"] == "Alice"
        assert imported[0]["auth_source"] == "external"

        # Add local bob, link to Jellyfin Bob, then unlink back to local password.
        bob_id = next(item["id"] for item in listed if item["username"] == "Bob")
        added = cli_process.run(
            "user",
            "add",
            "bob",
            "--role",
            "editor",
            "--password-stdin",
            environment=env,
            stdin="local-password-1\n",
        )
        assert added.returncode == 0, added.stderr
        linked = json.loads(cli_process.run("user", "link", "bob", bob_id, environment=env).stdout)
        assert linked["auth_source"] == "external"

        # Text list prints AUTH column.
        text_list = cli_process.run("user", "list", "--output", "text", environment=env)
        assert text_list.returncode == 0, text_list.stderr
        assert "AUTH" in text_list.stdout.splitlines()[0]
        assert "external" in text_list.stdout

        unlinked = json.loads(
            cli_process.run(
                "user",
                "unlink",
                "bob",
                "--password-stdin",
                environment=env,
                stdin="detached-password-1\n",
            ).stdout
        )
        assert unlinked["auth_source"] == "local"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        jellyfin.shutdown()

    # Offline commands on the stopped database.
    offline_env = {**os.environ}
    offline_env.pop("SOLARR_URL", None)
    offline_env.pop("SOLARR_API_KEY", None)
    for refused in (
        ("import-list",),
        ("import", "jf-bob"),
        ("link", "Alice", "jf-alice"),
    ):
        result = cli_process.run(
            "--database", str(database), "user", *refused, environment=offline_env
        )
        assert result.returncode != 0
        assert "requires a running host" in result.stderr

    ext_off = cli_process.run(
        "--database", str(database), "user", "external-sign-in", "on", environment=offline_env
    )
    assert ext_off.returncode == 0, ext_off.stderr
    assert json.loads(ext_off.stdout) == {"auto_create": True}

    off_unlink = cli_process.run(
        "--database",
        str(database),
        "user",
        "unlink",
        "Alice",
        "--password-stdin",
        environment=offline_env,
        stdin="offline-local-pass\n",
    )
    assert off_unlink.returncode == 0, off_unlink.stderr
    assert json.loads(off_unlink.stdout)["auth_source"] == "local"
