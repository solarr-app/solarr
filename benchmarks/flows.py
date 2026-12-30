"""The user flows a benchmark times, and the host they run against.

Each flow is what one person does in the web UI (or what a companion app does
through the compatibility API), issued as the HTTP requests that client sends.
A flow is a sequence of named steps; every step is one request, except the
automatic search, which is timed from the request until the search ends, as the
person waiting for it sees it.

Flows run in-process over ASGI (``TestClient``): no socket, no browser, so a
timing is the host's work plus a constant client overhead that both sides of a
comparison pay alike. With ``server`` the host is served by uvicorn on a local
socket instead, as a deployment serves it, and the same requests travel over
HTTP; the timings then include the server and the loopback connection.
"""

from __future__ import annotations

import gc
import re
import socket
import sqlite3
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, Self, cast

from benchmarks import plugins

if TYPE_CHECKING:
    import httpx2 as httpx
    from starlette.types import ASGIApp, Receive, Scope, Send

API_KEY = "bench"
HEADERS = {"X-Api-Key": API_KEY}
PROFILE = "hd"
#: What the controlled indexer offers for an unqualified query.
PROFILE_BODY = {"key": PROFILE, "name": "HD", "groups": [["bluray-1080p"]]}
PAGE = 50

#: Every tenth seeded movie is imported while seeding, so the library has
#: files, history and a queue; flows take their targets from the others.
ACQUIRED_EVERY = 10
#: Ids above any seeded title, for titles a flow adds itself.
FRESH = 1_000_000


class BenchError(RuntimeError):
    """A step did not answer as the flow needs, so its timings mean nothing."""


class _Stoppable(Protocol):
    def shutdown(self) -> None: ...


@dataclass(slots=True)
class Sample:
    seconds: float
    #: None where the step's statements run on threads the count cannot see.
    statements: int | None


@dataclass(slots=True)
class Recorder:
    """Samples per ``flow/step``; nothing is kept while ``recording`` is off."""

    recording: bool = False
    samples: dict[str, list[Sample]] = field(default_factory=dict[str, list[Sample]])

    def add(self, name: str, sample: Sample) -> None:
        if self.recording:
            self.samples.setdefault(name, []).append(sample)


class StatementCounter:
    """SQL statements a request runs on its own thread or the threadpool.

    The context marking a request follows ``run_in_threadpool`` but not threads
    a service starts itself (a search operation's worker, a parallel queue read),
    so those statements are not counted. Background pollers sharing the engine
    are not counted either, which is the point.
    """

    def __init__(self) -> None:
        self.count = 0
        self._in_request: ContextVar[bool] = ContextVar("in_request", default=False)

    def __enter__(self) -> Self:
        from sqlalchemy import event
        from sqlalchemy.engine import Engine

        event.listen(Engine, "before_cursor_execute", self._seen)
        return self

    def __exit__(self, *_exception: object) -> None:
        from sqlalchemy import event
        from sqlalchemy.engine import Engine

        event.remove(Engine, "before_cursor_execute", self._seen)

    def _seen(self, *_arguments: object, **_keywords: object) -> None:
        if self._in_request.get():
            self.count += 1

    def wrap(self, app: ASGIApp) -> ASGIApp:
        async def counted(scope: Scope, receive: Receive, send: Send) -> None:
            token = self._in_request.set(scope["type"] == "http")
            try:
                await app(scope, receive, send)
            finally:
                self._in_request.reset(token)

        return counted


@dataclass(slots=True)
class Host:
    """One started host, its library root, and where its timings go."""

    #: A ``TestClient`` over ASGI, or an HTTP client of a uvicorn server.
    client: httpx.Client
    library: Path
    recorder: Recorder
    counter: StatementCounter
    seeded: Seeded
    #: The host's services, for work its scheduler would start (RSS sync).
    runtime: Any
    flow: str = ""
    #: Facts one iteration's flows hand each other, such as an added target.
    handoff: dict[str, str] = field(default_factory=dict[str, str])

    def call(
        self,
        step: str | None,
        method: str,
        path: str,
        *,
        expect: int = 200,
        params: dict[str, Any] | list[tuple[str, Any]] | None = None,
        json: object = None,
    ) -> Any:
        """One request, timed as ``flow/step`` unless ``step`` is None."""

        if step is not None:
            _settle()
        before = self.counter.count
        started = time.perf_counter()
        response = self.client.request(method, path, headers=HEADERS, params=params, json=json)
        elapsed = time.perf_counter() - started
        if response.status_code != expect:
            raise BenchError(
                f"{method} {path} answered {response.status_code}, not {expect}: "
                f"{response.text[:300]}"
            )
        if step is not None:
            self.recorder.add(f"{self.flow}/{step}", Sample(elapsed, self.counter.count - before))
        return response.json() if response.content else None

    @contextmanager
    def timed(self, step: str) -> Generator[None]:
        """A wait timed as one step; its statements run on a worker, so none are counted."""

        _settle()
        started = time.perf_counter()
        yield
        self.recorder.add(f"{self.flow}/{step}", Sample(time.perf_counter() - started, None))


def _settle() -> None:
    """Run a full collection before a timed step, untimed.

    Over a library's held modules a full collection takes about 100 ms at
    1,000 titles. It lands in whichever request crosses the threshold, which
    split a step's samples into two clusters at random. Collecting first keeps
    it out of the timings; young-generation collections inside a request are
    still timed.
    """

    gc.collect()


# -- the host -----------------------------------------------------------------


@contextmanager
def started(
    database: Path, library: Path, counter: StatementCounter, *, server: bool = False
) -> Generator[tuple[httpx.Client, Any]]:
    """A host over ``database`` and its runtime, with its background services stopped.

    The acquisition monitor would import completed downloads on its own and the
    scheduler would run tasks mid-measurement; a flow imports explicitly so the
    import is a step it can time. Search operations keep running: the UI's
    automatic search is one. With ``server`` uvicorn serves the host on a free
    local port and the client speaks HTTP to it.
    """

    from fastapi.testclient import TestClient

    from solarr.accounts.service import InitialAdmin
    from solarr.api.app import create_app

    with _serve_collection():
        app = create_app(
            database,
            API_KEY,
            library_root=library,
            # Never a built client: a base worktree has none, and serving one
            # adds middleware to every request on one side of a comparison only.
            frontend_root=library.parent / "no-frontend",
            plugins=plugins.bench_plugins(),
            # A household has its administrator; without one every start warns.
            initial_admin=InitialAdmin("bench", "bench password"),
        )
        if server:
            with _served(counter.wrap(app)) as client:
                yield client, _quiet(app.state.runtime)
            return
        # A server error is the flow's failure to report, not the run's to abort.
        with TestClient(counter.wrap(app), raise_server_exceptions=False) as client:
            yield client, _quiet(app.state.runtime)


@contextmanager
def _serve_collection() -> Generator[None]:
    """Collect garbage as ``solarr serve`` does while the host runs.

    Serve raises CPython's collection thresholds. Under the defaults
    a full collection followed nearly every catalog write at 10,000 titles,
    which a served host does not run. A revision older than the setting
    served with the defaults, so it keeps them.
    """

    try:
        from solarr.cli import SERVE_GC_THRESHOLDS
    except ImportError:
        yield
        return
    before = gc.get_threshold()
    gc.set_threshold(*SERVE_GC_THRESHOLDS)
    try:
        yield
    finally:
        gc.set_threshold(*before)


def _quiet(runtime: Any) -> Any:
    """Stop the services that would act on their own mid-measurement."""

    for name in ("scheduler", "acquisition_monitor"):
        service = cast(_Stoppable | None, getattr(runtime, name, None))
        if service is not None:
            service.shutdown()
    return runtime


@contextmanager
def _served(app: ASGIApp) -> Generator[httpx.Client]:
    """``app`` served by uvicorn on a free loopback port, and a client of it.

    The access log is off: a deployment may keep one, but writing it would
    charge every request with a console write the ASGI side never pays.
    """

    import httpx2 as httpx
    import uvicorn

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        port = cast(tuple[str, int], listener.getsockname())[1]
        config = uvicorn.Config(
            app,
            log_level="warning",
            access_log=False,
            lifespan="on",
            # As ``solarr serve`` runs it (``cli.SERVER_KEEP_ALIVE_SECONDS``):
            # at uvicorn's 5 s default a step after a long one could find the
            # reused connection closed.
            timeout_keep_alive=75,
            server_header=False,
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 60
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise BenchError("uvicorn did not start")
                time.sleep(0.001)
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60) as client:
                yield client
        finally:
            server.should_exit = True
            thread.join(30)
            # A host still running would race the next one over its database.
            if thread.is_alive():
                raise BenchError("uvicorn did not stop within 30 s")
    finally:
        listener.close()


def copy_database(source: Path, target: Path) -> Path:
    """A consistent copy, WAL included, that a host may migrate and write."""

    with sqlite3.connect(source) as reading, sqlite3.connect(target) as writing:
        reading.backup(writing)
    return target


# -- seeding ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Scale:
    movies: int
    series: int

    @classmethod
    def of(cls, titles: int) -> Scale:
        # The household shape the scale seed uses: nine movies to one series.
        series = max(titles // 10, 1)
        return cls(max(titles - series, ACQUIRED_EVERY), series)


def configure(host: Host, downloads: Path) -> None:
    """The settings a household has before it adds anything."""

    host.call(None, "POST", "/api/v1/quality-profiles", expect=201, json=PROFILE_BODY)
    # A root folder has to exist to be added.
    host.library.mkdir(parents=True, exist_ok=True)
    host.call(None, "POST", "/api/v1/root-folders", expect=201, json={"path": str(host.library)})
    for path, body in (
        (
            "/api/v1/metadata-providers",
            {"key": "synthetic", "name": "Synthetic", "plugin_id": "bench.synthetic-metadata"},
        ),
        (
            "/api/v1/indexers",
            {
                "key": "indexer",
                "name": "Controlled indexer",
                "plugin_id": "example.pipeline.indexer",
                "configuration": {"endpoint": "http://controlled.invalid", "protocol": "torrent"},
            },
        ),
        (
            "/api/v1/download-clients",
            {
                "key": "client",
                "name": "Client",
                "plugin_id": "example.pipeline.client",
                "configuration": {"directory": str(downloads)},
            },
        ),
    ):
        host.call(None, "POST", path, json={"configuration": {}} | body)


def add(host: Host, step: str | None, kind: str, index: int) -> str:
    namespace = "tmdb" if kind == "movie" else "tvdb"
    added = host.call(
        step,
        "POST",
        "/api/v1/library",
        expect=201,
        json={
            "kind": kind,
            "namespace": namespace,
            "id": plugins.identifier(index),
            "profile": PROFILE,
            "root_folder": str(host.library),
        },
    )
    return cast(str, added["target"])


@dataclass(frozen=True, slots=True)
class Seeded:
    """The targets seeding created, by synthetic index."""

    movies: list[str]
    series: list[str]


def seed(host: Host, scale: Scale, progress: Callable[[str], None]) -> Seeded:
    """Add every title through discovery, then grab and import a tenth of the movies."""

    for index in range(scale.movies):
        host.seeded.movies.append(add(host, None, "movie", index))
        if index % 1000 == 999:
            progress(f"seeded {index + 1}/{scale.movies} movies")
    for index in range(scale.series):
        host.seeded.series.append(add(host, None, "series", index))
    for index in range(0, scale.movies, ACQUIRED_EVERY):
        target = host.seeded.movies[index]
        item = first_item(host, None, target)
        started = host.call(
            None,
            "POST",
            "/api/v1/acquisitions",
            expect=201,
            json={"target": target, "items": [item]},
        )
        host.call(None, "POST", f"/api/v1/acquisitions/{started['id']}/import")
        if index // ACQUIRED_EVERY % 100 == 99:
            progress(f"imported {index // ACQUIRED_EVERY + 1}/{scale.movies // ACQUIRED_EVERY}")
    progress(f"seeded {scale.movies} movies, {scale.series} series")
    return host.seeded


def settle(host: Host) -> None:
    """Read Library once, untimed, so the next flow starts on a settled host.

    A flow that ends on a write, or whose reads finished before its write
    committed (``reads_during_write`` at 10,000 titles), left the next flow's
    first read to absorb it, and that step was charged for another flow's
    work. Held reads catch up on every write when Library is read.
    """

    host.call(None, "GET", "/api/v1/library", params={"page_size": PAGE})


def iterations(scale: Scale) -> int:
    """How many iterations find a target no earlier one touched."""

    return min(scale.movies // ACQUIRED_EVERY, scale.series)


def first_item(host: Host, step: str | None, target: str) -> str:
    detail = host.call(step, "GET", f"/api/v1/library/{target}")
    return cast(str, detail["items"][0]["key"])


# -- flows --------------------------------------------------------------------
#
# Each takes the host and the iteration number; the iteration picks targets no
# earlier iteration touched, so every repetition does the same amount of work.


def open_app(host: Host, _iteration: int) -> None:
    """What the shell asks for when the web UI loads, before any page."""

    host.call("health", "GET", "/api/v1/health")
    host.call("active searches", "GET", "/api/v1/search-operations")
    host.call("library fields", "GET", "/api/v1/library/fields")
    host.call("quality profiles", "GET", "/api/v1/quality-profiles")
    host.call("tags", "GET", "/api/v1/tags")


def browse_library(host: Host, iteration: int) -> None:
    """Open Library, page through it, search it, filter it, re-sort it."""

    host.call("first page", "GET", "/api/v1/library", params={"page_size": PAGE})
    host.call("next page", "GET", "/api/v1/library", params={"page_size": PAGE, "page": 2})
    word = plugins.WORDS[iteration % len(plugins.WORDS)]
    host.call("search", "GET", "/api/v1/library", params={"page_size": PAGE, "query": word})
    host.call(
        "missing only",
        "GET",
        "/api/v1/library",
        params={"page_size": PAGE, "missing_only": True},
    )
    host.call("movies only", "GET", "/api/v1/library", params={"page_size": PAGE, "kind": "movie"})
    host.call("sort by size", "GET", "/api/v1/library", params={"page_size": PAGE, "sort": "size"})


def add_movie(host: Host, iteration: int) -> None:
    """Search for a new movie, add it, land on its page, back to Library."""

    index = FRESH + iteration
    term = plugins.movie_title(index)
    host.call(
        "discover",
        "GET",
        "/api/v1/metadata/search",
        params={"query": term, "kind": "movie"},
    )
    target = add(host, "add", "movie", index)
    host.call("open title", "GET", f"/api/v1/library/{target}")
    host.call("library after add", "GET", "/api/v1/library", params={"page_size": PAGE})
    host.handoff["added movie"] = target


def add_series(host: Host, iteration: int) -> None:
    """Search for a new series, add it with its episodes, land on its page."""

    index = FRESH + iteration
    host.call(
        "discover",
        "GET",
        "/api/v1/metadata/search",
        params={"query": plugins.series_title(index), "kind": "series"},
    )
    target = add(host, "add", "series", index)
    host.call("open title", "GET", f"/api/v1/library/{target}")
    host.call("library after add", "GET", "/api/v1/library", params={"page_size": PAGE})


def open_title(host: Host, iteration: int) -> None:
    """A title page with its queue and searches, the way the detail view loads."""

    target = host.seeded.movies[iteration * ACQUIRED_EVERY]  # one with a file and history
    host.call("detail", "GET", f"/api/v1/library/{target}")
    host.call("queue", "GET", "/api/v1/queue", params={"target": target, "page_size": PAGE})
    host.call("searches", "GET", "/api/v1/search-operations", params={"target": target})


def interactive_search(host: Host, iteration: int) -> None:
    """Search a movie by hand, grab the accepted release, import it."""

    target = host.seeded.movies[iteration * ACQUIRED_EVERY + 5]
    item = first_item(host, "open title", target)
    releases = host.call(
        "search releases",
        "GET",
        "/api/v1/releases",
        params=[("target", target), ("items", item)],
    )
    chosen = next((row for row in releases if row["grabbable"]), None)
    if chosen is None:
        raise BenchError(f"no grabbable release for {target}")
    grabbed = host.call(
        "grab",
        "POST",
        "/api/v1/releases/grab",
        expect=201,
        json={"candidate": chosen["id"]},
    )
    host.call("import", "POST", f"/api/v1/acquisitions/{grabbed['id']}/import")
    host.call("title after import", "GET", f"/api/v1/library/{target}")


def automatic_search(host: Host, iteration: int) -> None:
    """Start a series episode's automatic search, wait for it, import the grab."""

    target = host.seeded.series[iteration]
    item = first_item(host, "open title", target)
    started = host.call(
        "start search",
        "POST",
        "/api/v1/search-operations",
        expect=202,
        json={"target": target, "items": [item]},
    )
    with host.timed("search until finished"):
        operation = started
        deadline = time.monotonic() + 30
        while operation["ended"] is None:
            if time.monotonic() > deadline:
                raise BenchError(f"search {started['id']} did not end")
            time.sleep(0.01)
            operation = host.call(None, "GET", f"/api/v1/search-operations/{started['id']}")
    if operation["acquisition"] is None:
        raise BenchError(f"search for {target} ended {operation['outcome']}")
    host.call("import", "POST", f"/api/v1/acquisitions/{operation['acquisition']}/import")
    host.call("queue after import", "GET", "/api/v1/queue", params={"page_size": PAGE})


def edit_monitoring(host: Host, iteration: int) -> None:
    """Unmonitor a title, see Library again, monitor it back."""

    target = host.seeded.movies[iteration * ACQUIRED_EVERY + 7]
    host.call("unmonitor", "PUT", f"/api/v1/library/{target}/monitoring", json={"monitored": False})
    host.call("library after edit", "GET", "/api/v1/library", params={"page_size": PAGE})
    host.call("monitor", "PUT", f"/api/v1/library/{target}/monitoring", json={"monitored": True})


def activity(host: Host, _iteration: int) -> None:
    """Queue, History, Wanted and two weeks of Calendar."""

    host.call("queue", "GET", "/api/v1/queue", params={"page_size": PAGE})
    host.call("history", "GET", "/api/v1/history", params={"page_size": PAGE})
    host.call("wanted", "GET", "/api/v1/wanted", params={"page_size": PAGE})
    start = plugins.EPOCH
    host.call(
        "calendar",
        "GET",
        "/api/v1/calendar",
        params={"start": start.isoformat(), "end": (start + timedelta(days=14)).isoformat()},
    )


def compat_clients(host: Host, _iteration: int) -> None:
    """What a companion app polls: both libraries, both queues, recent history."""

    host.call("sonarr series", "GET", "/sonarr/api/v3/series")
    host.call("radarr movies", "GET", "/radarr/api/v3/movie")
    host.call("sonarr queue", "GET", "/sonarr/api/v3/queue")
    host.call("radarr queue", "GET", "/radarr/api/v3/queue")
    host.call("radarr history", "GET", "/radarr/api/v3/history", params={"pageSize": PAGE})


def manual_import(host: Host, iteration: int) -> None:
    """Point Manual Import at a folder holding one release, review it, import it."""

    index = iteration * ACQUIRED_EVERY + 3
    target = host.seeded.movies[index]
    folder = host.library.parent / "incoming" / str(iteration)
    folder.mkdir(parents=True)
    name = f"{plugins.movie_title(index).replace(' ', '.')}.{plugins.movie(index).year}"
    (folder / f"{name}.1080p.BluRay.x264-GRP.mkv").write_bytes(b"manual import payload")
    scan = host.call("scan folder", "GET", "/api/v1/manual-import", params={"folder": str(folder)})
    proposals = [file["proposal"] for file in scan["files"] if file.get("proposal")]
    if [proposal["target"] for proposal in proposals] != [target]:
        raise BenchError(f"the scan of {folder} proposed {proposals}, not {target}")
    files = [
        {key: proposal[key] for key in ("path", "target", "item_keys")} for proposal in proposals
    ]
    body = {"folder": str(folder), "files": files}
    host.call("preview", "POST", "/api/v1/manual-import/preview", json=body)
    outcome = host.call("import", "POST", "/api/v1/manual-import", json=body)
    if outcome["imported"] != 1:
        raise BenchError(f"manual import of {target} answered {outcome}")
    host.call("title after import", "GET", f"/api/v1/library/{target}")


#: A movie file name every imported movie's name differs from, so a preview
#: under it has a rename to offer.
_RENAMED = "{Movie Title}{ (Release Year)} {Quality Full}"


def organize_files(host: Host, iteration: int) -> None:
    """Preview renaming a title's file to the naming format, apply it, see the title.

    The movie format changes untimed before the preview and back after, so
    the target's file has a rename and no other flow sees the format.
    """

    target = host.seeded.movies[iteration * ACQUIRED_EVERY]  # one with a file
    owner, key = target.split("/", 1)
    naming = host.call(None, "GET", "/api/v1/naming")
    [movie] = [scheme for scheme in naming["schemes"] if scheme["owner"] == "movie"]
    held = {field["key"]: field["value"] for field in movie["fields"]}
    host.call(None, "PUT", "/api/v1/naming/movie", json={"values": held | {"movie_file": _RENAMED}})
    try:
        operation = host.call(
            "preview",
            "POST",
            "/api/v1/file-organization/preview",
            json={"target": {"owner": owner, "key": key}},
        )
        ready = [entry["id"] for entry in operation["entries"] if entry["status"] == "ready"]
        if not ready:
            raise BenchError(f"the preview of {target} offered no rename: {operation['entries']}")
        path = f"/api/v1/file-organization/{operation['id']}"
        host.call("apply", "POST", f"{path}/apply", expect=202, json={"entry_ids": ready})
        with host.timed("apply until finished"):
            deadline = time.monotonic() + 30
            while operation["state"] in {"previewed", "queued", "running"}:
                if time.monotonic() > deadline:
                    raise BenchError(f"organization {operation['id']} did not finish")
                time.sleep(0.01)
                operation = host.call(None, "GET", path)
        if operation["state"] != "completed":
            raise BenchError(f"organization of {target} ended {operation['state']}")
        host.call("title after organize", "GET", f"/api/v1/library/{target}")
    finally:
        host.call(None, "PUT", "/api/v1/naming/movie", json={"values": held})


#: A base revision may still count "wanted item set(s)".
_JUDGED = re.compile(
    r"; (\d+) of (\d+) (?:match(?:es)?|wanted item set\(s\)) judged, (\d+) grabbed"
)


def rss_sync(host: Host, _iteration: int) -> None:
    """One RSS pass, as the scheduler runs it every 15 minutes.

    The feed holds library movies at a quality the profile refuses, so the
    pass resolves and judges every release and grabs nothing, leaving the
    library as it found it for the other flows.
    """

    with host.timed("sync pass"):
        summary = cast(str, host.runtime.rss_sync.run())
    judged = _JUDGED.search(summary)
    if judged is None or int(judged[1]) == 0 or int(judged[3]) != 0 or "failed" in summary:
        raise BenchError(f"the RSS pass ended: {summary}")


#: The synthetic media server's instance key.
_MEDIA_SERVER = "media"


def cleanup(host: Host, _iteration: int) -> None:
    """Scan the media server's watch history for cleanup, then read the candidates.

    The server reports every seeded title added 90 days ago and never
    watched, so every title with a file is a candidate at 60 days.
    """

    servers = host.call(None, "GET", "/api/v1/media-servers")
    if not any(server["key"] == _MEDIA_SERVER for server in servers):
        host.call(
            None,
            "POST",
            "/api/v1/media-servers",
            json={
                "key": _MEDIA_SERVER,
                "name": "Synthetic media server",
                "plugin_id": "bench.synthetic-media-server",
                "configuration": {
                    "movies": str(len(host.seeded.movies)),
                    "series": str(len(host.seeded.series)),
                },
            },
        )
    scan = host.call(
        "start scan",
        "POST",
        "/api/v1/cleanup/scans",
        expect=202,
        json={"instance_key": _MEDIA_SERVER, "age_days": 60},
    )
    with host.timed("scan until finished"):
        deadline = time.monotonic() + 30
        while scan["state"] in {"queued", "running"}:
            if time.monotonic() > deadline:
                raise BenchError(f"cleanup scan {scan['id']} did not finish")
            time.sleep(0.01)
            scan = host.call(None, "GET", f"/api/v1/cleanup/scans/{scan['id']}")
    if scan["state"] != "completed":
        raise BenchError(f"cleanup scan ended {scan['state']}: {scan['message']}")
    page = host.call(
        "candidates",
        "GET",
        "/api/v1/cleanup/candidates",
        params={"scan_id": scan["id"], "limit": PAGE},
    )
    if not page["total"]:
        raise BenchError(f"cleanup scan {scan['id']} found no candidates: {page}")


#: Threads reading Library while ``reads_during_write`` adds a series.
READERS = 4


def reads_during_write(host: Host, iteration: int) -> None:
    """Library reads by several people while another adds a series.

    Four threads read the first Library page over and over, from just before
    the add until it answers. Each read is a sample, so the step shows how
    long a read waits behind a write and the catalog rebuild it causes.
    Requests on several threads share the statement count, so none is kept.
    """

    _settle()
    done = threading.Event()
    reads: list[float] = []
    failures: list[str] = []
    lock = threading.Lock()

    def read() -> None:
        while not done.is_set():
            started = time.perf_counter()
            response = host.client.get(
                "/api/v1/library", headers=HEADERS, params={"page_size": PAGE}
            )
            elapsed = time.perf_counter() - started
            with lock:
                if response.status_code != 200:
                    failures.append(f"a read answered {response.status_code}")
                    done.set()
                reads.append(elapsed)

    threads = [threading.Thread(target=read, daemon=True) for _ in range(READERS)]
    for thread in threads:
        thread.start()
    try:
        started = time.perf_counter()
        added = host.client.post(
            "/api/v1/library",
            headers=HEADERS,
            json={
                "kind": "series",
                "namespace": "tvdb",
                "id": plugins.identifier(FRESH * 3 + iteration),
                "profile": PROFILE,
                "root_folder": str(host.library),
            },
        )
        write = time.perf_counter() - started
    finally:
        done.set()
        for thread in threads:
            thread.join(30)
    if added.status_code != 201:
        raise BenchError(f"the add answered {added.status_code}: {added.text[:300]}")
    if failures or not reads:
        raise BenchError(failures[0] if failures else "no read ran during the add")
    host.recorder.add(f"{host.flow}/add series", Sample(write, None))
    for seconds in reads:
        host.recorder.add(f"{host.flow}/library read meanwhile", Sample(seconds, None))


def remove_title(host: Host, iteration: int) -> None:
    """Remove the movie ``add_movie`` added this iteration, then see Library."""

    target = host.handoff.pop("added movie", None)
    if target is None:  # run without add_movie: add one untimed
        target = add(host, None, "movie", FRESH * 2 + iteration)
    host.call("remove", "DELETE", f"/api/v1/library/{target}")
    host.call("library after remove", "GET", "/api/v1/library", params={"page_size": PAGE})


FLOWS: dict[str, Callable[[Host, int], None]] = {
    "open_app": open_app,
    "browse_library": browse_library,
    "add_movie": add_movie,
    "add_series": add_series,
    "open_title": open_title,
    "interactive_search": interactive_search,
    "automatic_search": automatic_search,
    "edit_monitoring": edit_monitoring,
    "activity": activity,
    "compat_clients": compat_clients,
    "manual_import": manual_import,
    "organize_files": organize_files,
    "rss_sync": rss_sync,
    "cleanup": cleanup,
    "reads_during_write": reads_during_write,
    "remove_title": remove_title,
}


def cold_start(
    database: Path,
    library: Path,
    work: Path,
    recorder: Recorder,
    counter: StatementCounter,
    *,
    server: bool = False,
) -> None:
    """A restart: the host starting over the seeded library and its first read."""

    database = copy_database(database, work / "cold.db")
    started_at = time.perf_counter()
    with started(database, library, counter, server=server) as (client, runtime):
        ready = time.perf_counter()
        recorder.add("cold_start/startup", Sample(ready - started_at, None))
        host = Host(client, library, recorder, counter, Seeded([], []), runtime, flow="cold_start")
        host.call("first library page", "GET", "/api/v1/library", params={"page_size": PAGE})
    for suffix in ("", "-wal", "-shm"):
        Path(f"{database}{suffix}").unlink(missing_ok=True)
