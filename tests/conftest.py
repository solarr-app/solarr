"""Helpers shared by the app tests: entry points, plugins, HTTP servers, migrations."""

from __future__ import annotations

import atexit
import gc
import inspect
import io
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator, Mapping
from contextlib import closing, contextmanager, redirect_stderr, redirect_stdout
from functools import wraps
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import import_module
from importlib.metadata import EntryPoint
from importlib.util import find_spec
from pathlib import Path
from pkgutil import iter_modules
from threading import Thread
from time import monotonic, sleep
from types import FunctionType, ModuleType
from typing import Any, cast, override
from unittest.mock import patch
from urllib.parse import urlsplit
from weakref import WeakKeyDictionary

import fastapi.dependencies.utils
import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute

import solarr.api
import solarr.builtins._tmdb_shared
import solarr.builtins._tvdb_shared
import solarr.library.scene_numbering
import solarr.storage.database
import solarr.system.update_check
from solarr.media import ItemPresentation, LibraryTarget, MediaItem, TargetPresentation
from solarr.media.info import FFPROBE_ENVIRONMENT
from solarr.plugins.channel import ScriptedPluginChannel
from solarr.plugins.registry import (
    HostPlugins,
    discover_download_clients,
    discover_indexers,
    discover_metadata_providers,
)

from .offline import sitecustomize

# Processes the tests start load the same refusal, by Python's own startup hook.
_OFFLINE = str(Path(sitecustomize.__file__).parent)
if _OFFLINE not in os.environ.get("PYTHONPATH", "").split(os.pathsep):
    os.environ["PYTHONPATH"] = os.pathsep.join(
        filter(None, (_OFFLINE, os.environ.get("PYTHONPATH")))
    )

# Plugins start through Python's fork server, whose socket adds 32 characters to the
# temporary folder. Linux allows 107 in all; a longer folder fails every activation.
if len(tempfile.gettempdir()) > 75:
    os.environ["TMPDIR"] = "/tmp"
    tempfile.tempdir = None

_real_migrate = solarr.storage.database.migrate
_migrated_template: Path | None = None
_use_migrated_template = True
_real_urlopen_thexem = solarr.library.scene_numbering.urlopen_thexem


def _offline_urlopen_thexem(url: str) -> bytes:
    """Keep tests from reaching the real thexem.info while allowing loopback servers."""

    host = urlsplit(url).hostname or ""
    if host in {"127.0.0.1", "localhost", "::1"}:
        return _real_urlopen_thexem(url)
    return b'{"result":"success","data":[]}'


def _offline_github_releases() -> bytes:
    """Keep tests from reaching the real GitHub."""

    return b"[]"


def _migrate_from_template(path: Path) -> None:
    """Migrate ``path``, copying a fresh database from one already migrated.

    Over a thousand tests each migrate a new database, about 0.3 s apiece
    through every revision. This worker runs the real migrations once
    into a template and copies it for every later fresh database; an existing
    database still goes through the real upgrade, as does every database of a
    test that takes the ``real_migrations`` fixture.
    """

    global _migrated_template
    if not _use_migrated_template or path.exists():
        _real_migrate(path)
        return
    if _migrated_template is None:
        directory = Path(tempfile.mkdtemp(prefix="solarr-migrated-"))
        atexit.register(shutil.rmtree, directory, ignore_errors=True)
        template = directory / "library.db"
        _real_migrate(template)
        # Should a revision ever enable WAL, everything into the main file first,
        # so copying that file alone still copies the database.
        with closing(sqlite3.connect(template)) as connection:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        _migrated_template = template
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_migrated_template, path)


def _bind_everywhere(original: object, replacement: object) -> None:
    for module in tuple(sys.modules.values()):
        if isinstance(module, ModuleType) and module.__name__.startswith("solarr"):
            for attribute, value in tuple(vars(module).items()):
                if value is original:
                    setattr(module, attribute, replacement)


# Before any test module imports it, so ``from ... import migrate`` binds this one.
_bind_everywhere(_real_migrate, _migrate_from_template)
_bind_everywhere(_real_urlopen_thexem, _offline_urlopen_thexem)
_bind_everywhere(solarr.system.update_check.fetch_github_releases, _offline_github_releases)


def _holds_state(function: object, seen: set[int]) -> bool:
    """Whether ``function`` closes over anything but text and stateless functions."""

    if not isinstance(function, FunctionType):
        return True
    if id(function) in seen:
        return False
    seen.add(id(function))
    values = [cell.cell_contents for cell in function.__closure__ or ()]
    return any(not isinstance(value, str) and _holds_state(value, seen) for value in values)


def _shared_when_stateless(build: Callable[[], APIRouter]) -> Callable[[], APIRouter]:
    shared: APIRouter | None = None

    @wraps(build)
    def build_router() -> APIRouter:
        nonlocal shared
        if shared is not None:
            return shared
        router = build()
        seen: set[int] = set()
        if all(
            isinstance(route, APIRoute) and not _holds_state(route.endpoint, seen)
            for route in router.routes
        ):
            shared = router
        return router

    return build_router


def _share_route_analysis() -> None:
    """Have the hosts of one worker share what FastAPI works out about their routes.

    Over a thousand tests each create a host, and reading the signatures of its
    routes took about half of such a test. A router built without arguments
    whose endpoints close over no state is the same for every host; one that
    keeps state, like the sign-in throttle, is still built for each.
    """

    for found in iter_modules(solarr.api.__path__):
        name = f"solarr.api.{found.name}.routes" if found.ispkg else f"solarr.api.{found.name}"
        if found.ispkg:
            if find_spec(name) is None:
                continue
        elif found.name in {
            "app",
            "contract",
            "kernel",
            "lifespan",
            "notifications",
            "services",
            "shared",
        }:
            continue
        module = import_module(name)
        build = getattr(module, "build_router", None)
        if build is not None and not inspect.signature(build).parameters:
            module.__dict__["build_router"] = _shared_when_stateless(build)

    read = fastapi.dependencies.utils.get_typed_signature
    # Weak, so an endpoint that closes over its host does not outlive it here.
    signatures: WeakKeyDictionary[Callable[..., object], inspect.Signature] = WeakKeyDictionary()

    def get_typed_signature(call: Callable[..., Any]) -> inspect.Signature:
        if not isinstance(call, FunctionType):
            return read(call)
        signature = signatures.get(call)
        if signature is None:
            signature = signatures[call] = read(call)
        return signature

    fastapi.dependencies.utils.__dict__["get_typed_signature"] = get_typed_signature


_share_route_analysis()

# A worker holds every collected test and imported module. CPython's defaults
# walk all of them again and again; collect young objects less often instead.
# A finished host is freed only by a full collection, so those must still come:
# with rarer ones a worker keeps every host it ever made.
gc.set_threshold(50_000, 10, 3)


def leave_out_of_collections() -> None:
    """Keep every object that exists now out of later garbage collections."""

    gc.collect()
    gc.freeze()


def pytest_collection_finish() -> None:
    leave_out_of_collections()


@pytest.fixture(autouse=True)
def _no_managed_plugin_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    """A contributor's own ``SOLARR_PLUGINS_DIR`` is never locked, pruned or loaded by a test."""

    monkeypatch.delenv("SOLARR_PLUGINS_DIR", raising=False)


@pytest.fixture(autouse=True)
def _no_ffprobe(monkeypatch: pytest.MonkeyPatch) -> None:
    """A host finds no ffprobe unless its test names one: the fixtures' videos are not videos."""

    monkeypatch.setenv(FFPROBE_ENVIRONMENT, "no-ffprobe-in-tests")


@pytest.fixture(autouse=True)
def _no_shared_tmdb_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test reaches TMDB with the shipped token, or gains default metadata sources by it."""

    monkeypatch.setattr(solarr.builtins._tmdb_shared, "SHARED_READ_TOKEN", "")


@pytest.fixture
def shared_tmdb_token(_no_shared_tmdb_token: None, monkeypatch: pytest.MonkeyPatch) -> str:
    """A build that ships a shared TMDB token (ADR-0083)."""

    token = "controlled-shared"
    monkeypatch.setattr(solarr.builtins._tmdb_shared, "SHARED_READ_TOKEN", token)
    return token


@pytest.fixture(autouse=True)
def _no_shared_tvdb_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test reaches TheTVDB with the shipped key, or gains a default source by it."""

    monkeypatch.setattr(solarr.builtins._tvdb_shared, "SHARED_API_KEY", "")


@pytest.fixture
def shared_tvdb_key(_no_shared_tvdb_key: None, monkeypatch: pytest.MonkeyPatch) -> str:
    """A build that ships a shared TheTVDB key (ADR-0083)."""

    key = "controlled-shared-tvdb"
    monkeypatch.setattr(solarr.builtins._tvdb_shared, "SHARED_API_KEY", key)
    return key


@pytest.fixture(autouse=True)
def _keep_gc_thresholds() -> Generator[None]:
    """``serve`` tunes the collector for the process; give the next test the original."""

    before = gc.get_threshold()
    yield
    gc.set_threshold(*before)


@pytest.fixture
def any_root_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    """Accept the fictional root folders of tests that file nothing."""

    def usable(_path: str) -> None:
        return None

    monkeypatch.setattr("solarr.library.service._unusable_root", usable)


@pytest.fixture
def real_migrations(monkeypatch: pytest.MonkeyPatch) -> None:
    """Migrate every database of the test through the real revisions."""

    monkeypatch.setattr(sys.modules[__name__], "_use_migrated_template", False)


def calls_of[**P, R](
    monkeypatch: pytest.MonkeyPatch, function: Callable[P, R]
) -> list[tuple[object, ...]]:
    """Every call of ``function``, however Solarr's modules came to name it.

    ``from x import f`` gives each importer its own binding, so patching one
    module misses the others and a count of what it sees can pass with the
    function called freely elsewhere. This wraps every binding, aliases included.
    Each call records its positional arguments, then its keyword values. Finding
    no binding raises, because an empty list would then pass any negative test.
    """

    calls: list[tuple[object, ...]] = []

    @wraps(function)
    def counted(*args: P.args, **kwargs: P.kwargs) -> R:
        calls.append((*args, *kwargs.values()))
        return function(*args, **kwargs)

    patched = 0
    for name, module in tuple(sys.modules.items()):
        if isinstance(module, ModuleType) and name.startswith("solarr"):
            for attribute, value in tuple(vars(module).items()):
                if value is function:
                    monkeypatch.setattr(module, attribute, counted)
                    patched += 1
    if patched == 0:
        raise AssertionError(
            f"no Solarr module binds {getattr(function, '__qualname__', repr(function))}"
        )
    return calls


def presented(target: LibraryTarget, title: str, labels: Mapping[str, str]) -> TargetPresentation:
    """A target as its module would name it, from each item's label by key."""

    return TargetPresentation(
        target,
        "title",
        title,
        title.casefold(),
        None,
        tuple(
            ItemPresentation(MediaItem(target, key), label, (index,))
            for index, (key, label) in enumerate(labels.items())
        ),
    )


def entry_point(name: str, value: str, group: str) -> EntryPoint:
    """One discovery candidate, without installing a distribution."""

    return EntryPoint(name=name, value=value, group=group)


def pipeline_plugins() -> HostPlugins:
    """The controlled metadata provider, indexer and download client.

    Together they let a host take a title from search through grab and import
    without a network; other kinds stay the installed ones.
    """

    return HostPlugins(
        indexers=discover_indexers(
            (entry_point("pipeline", "tests.fake_pipeline_plugins:indexer_definition", "x"),)
        ),
        download_clients=discover_download_clients(
            (
                entry_point(
                    "pipeline-client",
                    "tests.fake_pipeline_plugins:download_client_definition",
                    "x",
                ),
            )
        ),
        metadata_providers=discover_metadata_providers(
            (
                entry_point(
                    "controlled-metadata",
                    "tests.discovery_provider:definition",
                    "solarr.metadata_providers",
                ),
            )
        ),
        channel=ScriptedPluginChannel(),
    )


def refuse_writes(
    database: Path,
    table: str,
    message: str,
    *,
    when: str = "TRUE",
    events: tuple[str, ...] = ("INSERT", "UPDATE"),
) -> None:
    """Have the database fail writes to ``table``, once each row is written.

    A real storage failure at a real point in the transaction, stated without
    naming the private method that happens to perform the write.
    """

    with closing(sqlite3.connect(database)) as connection, connection:
        for event in events:
            connection.execute(
                f"CREATE TRIGGER refuse_{table}_{event} AFTER {event} ON {table} WHEN {when}"
                f" BEGIN SELECT RAISE(ABORT, '{message}'); END"
            )


def allow_writes(database: Path, table: str) -> None:
    """Undo :func:`refuse_writes`."""

    with closing(sqlite3.connect(database)) as connection, connection:
        triggers = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name GLOB ?",
            (f"refuse_{table}_*",),
        ).fetchall()
        assert triggers, f"no writes to {table} were refused"
        for (name,) in triggers:
            connection.execute(f"DROP TRIGGER {name}")


def downgrade_to(database: Path, revision: str) -> None:
    """Rewind ``database`` to ``revision``, as an upgrading host comes from."""

    from alembic import command
    from alembic.config import Config

    config = Config()
    config.set_main_option(
        "script_location", str(Path(solarr.storage.database.__file__).with_name("migrations"))
    )
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database}")
    command.downgrade(config, revision)


def run_cli(
    *arguments: str,
    environment: Mapping[str, str] | None = None,
    stdin: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run ``solarr.cli`` in this process, answering as its subprocess would.

    A subprocess costs about half a second of interpreter start and imports per
    call. The streams, environment and exit status a caller sees are the same;
    the database lease is an ``flock``, which conflicts within one process too.
    An unexpected exception propagates with its traceback instead of becoming
    exit status 1. Not thread-safe: the standard streams are process-wide, so
    tests of concurrent invocations, and of the ``python -m solarr.cli`` entry
    point itself, still start a real process.
    """

    from solarr import cli

    stdout, stderr = io.StringIO(), io.StringIO()
    with (
        patch.dict(os.environ, os.environ if environment is None else environment, clear=True),
        patch.object(sys, "stdin", io.StringIO(stdin or "")),
        redirect_stdout(stdout),
        redirect_stderr(stderr),
    ):
        try:
            returncode = cli.main(list(arguments))
        except SystemExit as exit_:
            code = exit_.code
            if code is None or isinstance(code, int):
                returncode = code or 0
            else:
                print(code, file=sys.stderr)
                returncode = 1
    return subprocess.CompletedProcess(
        ("solarr", *arguments), returncode, stdout.getvalue(), stderr.getvalue()
    )


class QuietHandler(BaseHTTPRequestHandler):
    """A request handler that keeps the test output free of access logs."""

    @override
    def log_message(self, format: str, *_arguments: object) -> None:
        del format


@pytest.fixture
def silent_port() -> Generator[int]:
    """A provider that accepts connections and never answers."""

    with socket.create_server(("127.0.0.1", 0), backlog=16) as listener:
        yield listener.getsockname()[1]


@contextmanager
def serve(handler: type[BaseHTTPRequestHandler]) -> Generator[str]:
    """Run ``handler`` on an ephemeral port for the duration of the block."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    # The default 0.5s poll interval is what ``shutdown()`` waits on at teardown.
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    try:
        host, port = cast(tuple[str, int], server.server_address)
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def enable_audiobooks(database: Path) -> None:
    """Switch audiobooks on, as a person does; a host reads it when it starts."""

    from solarr.storage.database import create_library_engine
    from solarr.storage.host_settings import HostSettingsStore

    solarr.storage.database.migrate(database)
    engine = create_library_engine(database)
    try:
        HostSettingsStore(engine).set("media_kind.enabled.audiobook", "true")
    finally:
        engine.dispose()


def enable_requests(database: Path) -> None:
    """Switch requests on, as an admin does; a host reads it when it starts."""

    from solarr.storage.database import create_library_engine
    from solarr.storage.host_settings import HostSettingsStore

    solarr.storage.database.migrate(database)
    engine = create_library_engine(database)
    try:
        HostSettingsStore(engine).set("requests.enabled", "true")
    finally:
        engine.dispose()


def wait_for(reached: Callable[[], bool]) -> None:
    deadline = monotonic() + 30
    while not reached():
        assert monotonic() < deadline, "timed out"
        sleep(0.01)
