"""Plugin-side dispatch. Only workers (or an explicitly injected test channel) own adapters."""

from __future__ import annotations

import json
import logging
import pickle
import sys
from collections.abc import Callable, Mapping
from importlib import import_module
from multiprocessing.connection import Connection
from threading import Lock, Thread
from time import monotonic
from typing import cast

from solarr.plugins.results import encode_result
from solarr_plugin_api import (
    CAPABILITIES_RETRY,
    CAPABILITIES_TTL,
    CapabilityCachingIndexer,
    DeadlineAwareDownloadClient,
    DeadlineAwareIndexer,
    DiscoveryMetadataProvider,
    DownloadClientInspection,
    DownloadClientListing,
    IdentifierBridgeProvider,
    IncrementalMetadataProvider,
    KindScopedIndexer,
    MetadataDiscoveryPage,
    MetadataUpdates,
    NfoIndexer,
    PersonMetadataProvider,
    ReleaseFetchError,
    ReleaseNfo,
    SeedingIndexer,
    TitleExploreProvider,
)

MAX_FRAME_BYTES = 16 * 1024 * 1024
POOLS = {
    "indexer": 4,
    "download client": 4,
    "metadata provider": 4,
    "notifier": 2,
    "media server": 4,
}
logger = logging.getLogger(__name__)


#: Errors that mean the same on both sides of a plugin call, subclasses included.
_SHARED_ERRORS = (TimeoutError, ReleaseFetchError)


def error_frame(error: BaseException) -> tuple[str, str]:
    """An adapter's error as its name and text, which is all that crosses the boundary."""

    kind = next((shared for shared in _SHARED_ERRORS if isinstance(error, shared)), type(error))
    return kind.__name__, str(error)


class AdapterRuntime:
    def __init__(self, adapter: object, kind: str, clock: Callable[[], float] = monotonic) -> None:
        self.adapter = adapter
        self.kind = kind
        self._clock = clock
        self._caps_lock = Lock()
        self._caps_until = 0.0

    def invoke(
        self, method: str, arguments: tuple[object, ...], keywords: dict[str, object], budget: float
    ) -> object:
        adapter = self.adapter
        started = monotonic()
        if self.kind == "indexer" and method == "search":
            if isinstance(adapter, CapabilityCachingIndexer) and self._caps_lock.acquire(False):
                try:
                    if self._clock() >= self._caps_until:
                        # Other calls may search by text while the first caps read waits.
                        if self._caps_until == 0.0:
                            adapter.adopt_capabilities(None)
                        try:
                            caps = adapter.read_capabilities(budget / 2)
                        except Exception as error:  # noqa: BLE001 -- failed caps degrade to text search
                            logger.warning(
                                "indexer capabilities read failed: %s", type(error).__name__
                            )
                            adapter.adopt_capabilities(None)
                            ttl = CAPABILITIES_RETRY
                        else:
                            adapter.adopt_capabilities(caps)
                            ttl = CAPABILITIES_TTL
                        self._caps_until = self._clock() + ttl.total_seconds()
                finally:
                    self._caps_lock.release()
            if isinstance(adapter, DeadlineAwareIndexer):
                method = "search_with_timeout"
                arguments = (*arguments, max(0.001, budget - (monotonic() - started)))
        elif self.kind == "download client" and method == "add":
            if isinstance(adapter, DeadlineAwareDownloadClient):
                method = "add_with_timeout"
                arguments = (*arguments, budget)
        elif method == "inspect" and not isinstance(adapter, DownloadClientInspection):
            method = "status"
        elif method == "transfers" and not isinstance(adapter, DownloadClientListing):
            # The same answer as an adapter with nothing to scope its listing by.
            return None
        elif method == "minimum_seeders" and not isinstance(adapter, SeedingIndexer):
            return 0
        elif method == "searches" and not isinstance(adapter, KindScopedIndexer):
            return True
        elif method == "read_nfo" and not isinstance(adapter, NfoIndexer):
            return ReleaseNfo("unsupported")
        elif method == "updated_since" and not isinstance(adapter, IncrementalMetadataProvider):
            return MetadataUpdates(None)
        elif method == "browse" and not isinstance(adapter, DiscoveryMetadataProvider):
            return MetadataDiscoveryPage(())
        elif (
            (method == "bridge_identifier" and not isinstance(adapter, IdentifierBridgeProvider))
            or (method == "explore_title" and not isinstance(adapter, TitleExploreProvider))
            or (method == "lookup_person" and not isinstance(adapter, PersonMetadataProvider))
        ):
            return None
        operation = cast(Callable[..., object], getattr(adapter, method))
        return operation(*arguments, **keywords)


def worker_main(
    connection: Connection,
    module: str,
    qualified_name: str,
    configuration: dict[str, str],
    kind: str,
    path: str | None = None,
) -> None:
    """Build once, answer concurrently, and serialize writes to the pipe.

    ``path`` is a managed plugin's folder, put first on the import path.
    """

    send_lock = Lock()

    def answer(identifier: str, ok: bool, value: object) -> None:
        try:
            payload = json.dumps((identifier, ok, value)).encode()
            if len(payload) > MAX_FRAME_BYTES:
                raise ValueError("plugin result exceeds 16 MiB")
        except Exception:  # noqa: BLE001 -- a bad answer fails its call, not the worker
            payload = json.dumps(
                (identifier, False, ("PluginError", "invalid or oversized plugin result"))
            ).encode()
        try:
            with send_lock:
                connection.send_bytes(payload)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    try:
        if path is not None:
            sys.path.insert(0, path)
        value: object = import_module(module)
        for part in qualified_name.split("."):
            value = getattr(value, part)
        factory = cast(Callable[[Mapping[str, str]], object], value)
        runtime = AdapterRuntime(factory(configuration), kind)
    except BaseException as error:  # noqa: BLE001 -- plugin process containment boundary
        answer("activate", False, error_frame(error))
        connection.close()
        return
    answer("activate", True, None)

    def invoke(
        identifier: str,
        method: str,
        args: tuple[object, ...],
        kwargs: dict[str, object],
        budget: float,
    ) -> None:
        try:
            result = encode_result(kind, method, runtime.invoke(method, args, kwargs, budget))
        except BaseException as error:  # noqa: BLE001 -- plugin process containment boundary
            answer(identifier, False, error_frame(error))
        else:
            answer(identifier, True, result)

    try:
        while True:
            payload = connection.recv_bytes(MAX_FRAME_BYTES)
            if payload == b"stop":
                return
            identifier, method, args, kwargs, budget = cast(
                tuple[str, str, tuple[object, ...], dict[str, object], float], pickle.loads(payload)
            )
            # The supervisor admits at most the kind's pool size, including
            # expired calls. Daemon threads cannot keep a stopped worker alive.
            Thread(
                target=invoke, args=(identifier, method, args, kwargs, budget), daemon=True
            ).start()
    except (EOFError, OSError):
        return
    finally:
        connection.close()
