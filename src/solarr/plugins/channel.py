"""Host-owned, deadline-bounded plugin calls (ADR-0067)."""

from __future__ import annotations

import io
import json
import logging
import os
import pickle
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from multiprocessing import (
    forkserver,
    get_all_start_methods,
    get_context,
    popen_forkserver,
    reduction,
    spawn,
    util,
)
from multiprocessing.connection import Connection
from multiprocessing.context import ForkServerProcess, set_spawning_popen
from multiprocessing.process import BaseProcess
from queue import Queue
from threading import Event, Lock, RLock, Thread
from time import monotonic
from typing import Protocol, cast, override
from uuid import uuid4

from solarr.plugins.discovery import FactoryReference
from solarr.plugins.registry import ActivationError, ConfigurationError
from solarr.plugins.results import decode_result, encode_result
from solarr.plugins.runtime import (
    MAX_FRAME_BYTES,
    POOLS,
    AdapterRuntime,
    error_frame,
    worker_main,
)
from solarr_plugin_api import ReleaseFetchError, call_deadline

logger = logging.getLogger(__name__)
Factory = Callable[[Mapping[str, str]], object]


class PluginUnavailable(ActivationError):
    """A worker is unavailable, independently of the external provider."""


class PluginStarting(PluginUnavailable):
    """Startup activation is pending; not a provider failure."""


class PluginCallInterrupted(PluginUnavailable):
    """The worker stopped while this call was in flight.

    Its request may already have reached the worker, and through it the
    provider, so whether the call took effect is unknown: a caller whose call
    has an external effect, such as adding a download, must not read this as
    a refusal.
    """


@dataclass(frozen=True, slots=True)
class Generation:
    instance: str
    token: str = field(default_factory=lambda: uuid4().hex)


@dataclass(frozen=True, slots=True)
class ChannelLimits:
    activation: float = 15.0
    probe: float = 15.0
    call: float = 30.0
    auth: float = 10.0
    snapshot: float = 120.0
    #: The most a connection's own answer timeout may raise a limit to.
    answer: float = 90.0
    grace: float = 10.0
    shutdown: float = 2.0
    backoff: float = 1.0


class PluginChannel(Protocol):
    limits: ChannelLimits
    asynchronous_startup: bool

    def activate(
        self, generation: Generation, factory: Factory, configuration: Mapping[str, str], kind: str
    ) -> None: ...
    def call(
        self,
        generation: Generation,
        method: str,
        arguments: tuple[object, ...] = (),
        *,
        timeout: float | None = None,
        keywords: dict[str, object] | None = None,
        on_late: Callable[[object], None] | None = None,
    ) -> object: ...
    def release(self, generation: Generation) -> None: ...
    def status(self, generation: Generation) -> tuple[str, str]: ...
    def failures(self, generation: Generation) -> int: ...
    def shutdown(self) -> None: ...


def _validate(kind: str, method: str, value: object) -> object:
    return decode_result(kind, method, encode_result(kind, method, value))


class InProcessPluginChannel:
    """Explicit test channel: fast deterministic adapters on the calling thread."""

    asynchronous_startup = False

    def __init__(
        self, limits: ChannelLimits | None = None, *, clock: Callable[[], float] = monotonic
    ) -> None:
        self.limits = limits if limits is not None else ChannelLimits()
        self._clock = clock
        self._adapters: dict[Generation, AdapterRuntime] = {}
        self._closed = False

    def activate(
        self, generation: Generation, factory: Factory, configuration: Mapping[str, str], kind: str
    ) -> None:
        if self._closed:
            raise PluginUnavailable("plugin channel stopped")
        self._adapters[generation] = AdapterRuntime(factory(configuration), kind, self._clock)

    def call(
        self,
        generation: Generation,
        method: str,
        arguments: tuple[object, ...] = (),
        *,
        timeout: float | None = None,
        keywords: dict[str, object] | None = None,
        on_late: Callable[[object], None] | None = None,
    ) -> object:
        if self._closed or generation not in self._adapters:
            raise PluginUnavailable("plugin generation released")
        runtime = self._adapters[generation]
        value = runtime.invoke(method, arguments, keywords or {}, timeout or self.limits.call)
        return _validate(runtime.kind, method, value)

    def release(self, generation: Generation) -> None:
        self._adapters.pop(generation, None)

    def status(self, generation: Generation) -> tuple[str, str]:
        return (
            ("available", "adapter available")
            if generation in self._adapters
            else ("unavailable", "plugin generation released")
        )

    def failures(self, generation: Generation) -> int:
        return 0

    def shutdown(self) -> None:
        self._closed = True
        self._adapters.clear()


@dataclass(slots=True)
class _Call:
    deadline: float
    method: str
    on_late: Callable[[object], None] | None = None
    done: Event = field(default_factory=Event)
    value: object = None
    error: Exception | None = None
    expired: bool = False
    completed_at: float | None = None

    def late(self) -> bool:
        """Whether the answer missed the deadline, or its caller stopped waiting.

        The one rule both the reader (a late answer goes to ``on_late``) and
        the caller (a late answer is a timeout) apply.
        """

        return self.expired or (
            self.completed_at is not None and self.completed_at >= self.deadline
        )


class _WorkerPopen(popen_forkserver.Popen):
    """The fork server's start, except that the worker does not run the host's main script.

    multiprocessing would import the parent's ``__main__`` again as ``__mp_main__``;
    for the ``solarr`` command that loads the CLI and its packages before a
    managed plugin's folder is on the import path, so the plugin would get
    Solarr's copies. The worker's target is importable by name, so it needs no
    main module: it then holds only what the fork server preloads. Otherwise
    this is ``popen_forkserver.Popen._launch`` (unchanged from Python 3.12 to 3.14).
    """

    def __init__(self, process_obj: BaseProcess) -> None:
        self._passed: list[int] = []
        super().__init__(process_obj)

    @override
    def duplicate_for_child(self, fd: int) -> int:
        self._passed.append(fd)
        return len(self._passed) - 1

    def _launch(self, process_obj: BaseProcess) -> None:
        preparation = {
            key: value
            for key, value in spawn.get_preparation_data(process_obj.name).items()
            if key not in ("init_main_from_name", "init_main_from_path")
        }
        buffer = io.BytesIO()
        set_spawning_popen(self)
        try:
            reduction.dump(preparation, buffer)
            reduction.dump(process_obj, buffer)
        finally:
            set_spawning_popen(None)
        self.sentinel, data = forkserver.connect_to_new_process(self._passed)
        # The child watches a duplicate of the data pipe to notice its parent is gone.
        parent_data = os.dup(data)
        self.finalizer = util.Finalize(self, _close, (parent_data, self.sentinel))
        with open(data, "wb", closefd=True) as stream:
            stream.write(buffer.getbuffer())
        self.pid = forkserver.read_signed(self.sentinel)


def _close(*descriptors: int) -> None:
    for descriptor in descriptors:
        os.close(descriptor)


class _WorkerProcess(ForkServerProcess):
    @staticmethod
    @override
    def _Popen(process_obj: BaseProcess) -> _WorkerPopen:
        return _WorkerPopen(process_obj)


class _WorkerState(Enum):
    """Where one generation's worker stands, derived from its fields."""

    RELEASED = "released"
    #: Crashed or stalled, inside its restart back-off.
    BACKED_OFF = "backed_off"
    #: Crashed or stalled, back-off over: the next call restarts it.
    RESTARTABLE = "restartable"
    STARTING = "starting"
    #: Activation failed; the generation answers that error.
    FAILED = "failed"
    READY = "ready"


@dataclass(slots=True)
class _Worker:
    generation: Generation
    factory_module: str
    factory_name: str
    configuration: dict[str, str]
    kind: str
    path: str | None = None
    calls: dict[str, _Call] = field(default_factory=dict)
    outgoing: Queue[bytes | None] = field(default_factory=Queue)
    process: BaseProcess | None = None
    connection: Connection | None = None
    ready: Event = field(default_factory=Event)
    stopped: bool = False
    error: Exception | None = None
    failures: int = 0
    restart_at: float = 0.0


class ProcessPluginChannel:
    """One supervised process per instance generation; no host thread runs plugin code."""

    asynchronous_startup = True

    def __init__(self, limits: ChannelLimits | None = None) -> None:
        self.limits = limits if limits is not None else ChannelLimits()
        self._lock = RLock()
        self._callbacks = Lock()
        self._workers: dict[Generation, _Worker] = {}
        self._closed = False
        self._stop = Event()
        self._monitor: Thread | None = None
        self._reapers: list[Thread] = []
        # Preload only the stable contract/runtime. Third-party imports happen
        # inside a worker's bounded activation, never in the shared forkserver.
        self._context = (
            get_context("forkserver")
            if "forkserver" in get_all_start_methods()
            else get_context("spawn")
        )
        if self._context.get_start_method() == "forkserver":
            self._context.set_forkserver_preload(["solarr_plugin_api", "solarr.plugins.runtime"])

    def activate(
        self, generation: Generation, factory: Factory, configuration: Mapping[str, str], kind: str
    ) -> None:
        module = (
            factory.module
            if isinstance(factory, FactoryReference)
            else getattr(factory, "__module__", "")
        )
        name = (
            factory.name
            if isinstance(factory, FactoryReference)
            else getattr(factory, "__qualname__", "")
        )
        if (
            not isinstance(module, str)
            or not isinstance(name, str)
            or not module
            or not name
            or "<locals>" in name
        ):
            raise ConfigurationError("process plugins require an importable factory")
        path = factory.path if isinstance(factory, FactoryReference) else None
        worker = _Worker(generation, module, name, dict(configuration), kind, path)
        with self._lock:
            if self._closed:
                raise PluginUnavailable("plugin channel stopped")
            if generation in self._workers:
                raise ValueError("plugin generation already active")
            self._workers[generation] = worker
            if self._monitor is None:
                self._monitor = Thread(
                    target=self._supervise, name="solarr-plugin-supervisor", daemon=True
                )
                self._monitor.start()
            self._launch(worker)
        if not worker.ready.wait(self.limits.activation):
            self.release(generation)
            raise TimeoutError("plugin activation deadline exceeded")
        if worker.error is not None:
            error = worker.error
            self.release(generation)
            raise error

    def _launch(self, worker: _Worker) -> None:
        worker.ready.clear()
        worker.error = None
        worker.stopped = False
        call = _Call(monotonic() + self.limits.activation, "activate")
        worker.calls["activate"] = call
        Thread(target=self._start, args=(worker,), name="solarr-plugin-start", daemon=True).start()

    def _start(self, worker: _Worker) -> None:
        parent, child = self._context.Pipe()
        start = (
            _WorkerProcess
            if self._context.get_start_method() == "forkserver"
            else self._context.Process
        )
        process = start(
            target=worker_main,
            args=(
                child,
                worker.factory_module,
                worker.factory_name,
                worker.configuration,
                worker.kind,
                worker.path,
            ),
            name=f"solarr-plugin-{worker.generation.instance}",
            daemon=True,
        )
        try:
            process.start()
            child.close()
            with self._lock:
                if (
                    self._closed
                    or worker.stopped
                    or self._workers.get(worker.generation) is not worker
                ):
                    self._stop_process(process, parent)
                    return
                worker.process = process
                worker.connection = parent
            Thread(
                target=self._read, args=(worker, parent), name="solarr-plugin-read", daemon=True
            ).start()
            Thread(
                target=self._write, args=(worker, parent), name="solarr-plugin-write", daemon=True
            ).start()
        except Exception as error:  # noqa: BLE001 -- OS/process start failures are availability
            child.close()
            parent.close()
            with self._lock:
                self._fail(
                    worker,
                    PluginUnavailable(f"plugin worker could not start: {type(error).__name__}"),
                )

    def _write(self, worker: _Worker, connection: Connection) -> None:
        while True:
            payload = worker.outgoing.get()
            if payload is None:
                return
            try:
                connection.send_bytes(payload)
            except (OSError, ValueError):
                return

    def _read(self, worker: _Worker, connection: Connection) -> None:
        try:
            while True:
                frame = json.loads(connection.recv_bytes(MAX_FRAME_BYTES))
                if not isinstance(frame, list) or len(frame) != 3:
                    raise TypeError("invalid plugin response frame")
                identifier, ok, value = cast(tuple[str, bool, object], frame)
                if not isinstance(identifier, str) or not isinstance(ok, bool):
                    raise TypeError("invalid plugin response frame")
                with self._lock:
                    if worker.stopped:
                        return
                    call = worker.calls.pop(identifier, None)
                    if call is None:
                        continue
                    if ok:
                        try:
                            call.value = (
                                None
                                if identifier == "activate"
                                else decode_result(worker.kind, call.method, cast(str, value))
                            )
                        except Exception as error:  # noqa: BLE001 -- result validation is a call error
                            call.error = error
                    else:
                        name, message = cast(tuple[str, str], value)
                        call.error = _answered_error(
                            name, message, activating=identifier == "activate"
                        )
                    call.completed_at = monotonic()
                    late = call.late()
                    if identifier != "activate" and not late and call.error is None:
                        worker.failures = 0
                    if identifier == "activate":
                        worker.error = call.error
                        worker.ready.set()
                    call.done.set()
                    callback = call.on_late if late and call.error is None else None
                if late:
                    logger.debug("dropped late plugin answer for %s", worker.generation.instance)
                if callback is not None:
                    with self._callbacks:
                        if not self._closed and not worker.stopped:
                            try:
                                callback(call.value)
                            except Exception:
                                logger.exception("could not persist a late download result")
        except (EOFError, OSError, ValueError, TypeError):
            with self._lock:
                if not worker.stopped and not self._closed:
                    self._fail(worker, worker.error or PluginUnavailable("plugin worker exited"))

    def call(
        self,
        generation: Generation,
        method: str,
        arguments: tuple[object, ...] = (),
        *,
        timeout: float | None = None,
        keywords: dict[str, object] | None = None,
        on_late: Callable[[object], None] | None = None,
    ) -> object:
        budget = self.limits.call if timeout is None else max(0.001, timeout)
        deadline = monotonic() + budget
        identifier = uuid4().hex
        payload = pickle.dumps((identifier, method, arguments, keywords or {}, budget))
        if len(payload) > MAX_FRAME_BYTES:
            raise ValueError("plugin request exceeds 16 MiB")
        with self._lock:
            worker = self._workers.get(generation)
            state = self._state(worker)
            if worker is None or state is _WorkerState.RELEASED:
                raise PluginUnavailable("plugin generation released")
            if state is _WorkerState.BACKED_OFF:
                raise PluginUnavailable("plugin worker is backed off after a crash or stall")
            if state is _WorkerState.RESTARTABLE:
                # Replace the worker object so old readers cannot affect it.
                replacement = _Worker(
                    generation,
                    worker.factory_module,
                    worker.factory_name,
                    worker.configuration,
                    worker.kind,
                    worker.path,
                    failures=worker.failures,
                )
                self._workers[generation] = replacement
                self._launch(replacement)
                raise PluginStarting("plugin worker restarting")
            if state is _WorkerState.STARTING:
                raise PluginStarting("plugin instance starting")
            if state is _WorkerState.FAILED and worker.error is not None:
                raise worker.error
            if len(worker.calls) >= POOLS[worker.kind]:
                raise PluginUnavailable("plugin worker has no available call slots")
            call = _Call(deadline, method, on_late)
            worker.calls[identifier] = call
            worker.outgoing.put(payload)
        if not call.done.wait(max(0.0, deadline - monotonic())):
            with self._lock:
                call.expired = True
            raise TimeoutError("plugin call deadline exceeded")
        if call.late():
            # The reader owns late callbacks, including the boundary race.
            raise TimeoutError("plugin call deadline exceeded")
        if call.error is not None:
            raise call.error
        return call.value

    def _state(self, worker: _Worker | None) -> _WorkerState:
        """The state ``status`` reports and ``call`` acts on; held under the lock."""

        if worker is None or self._closed:
            return _WorkerState.RELEASED
        if worker.stopped:
            if monotonic() < worker.restart_at:
                return _WorkerState.BACKED_OFF
            return _WorkerState.RESTARTABLE
        if not worker.ready.is_set():
            return _WorkerState.STARTING
        if worker.error is not None:
            return _WorkerState.FAILED
        return _WorkerState.READY

    def status(self, generation: Generation) -> tuple[str, str]:
        with self._lock:
            worker = self._workers.get(generation)
            state = self._state(worker)
            if worker is None or state is _WorkerState.RELEASED:
                return "unavailable", "plugin generation released"
            if state in {_WorkerState.BACKED_OFF, _WorkerState.RESTARTABLE}:
                # Restartable reads the same until a call restarts it.
                return "unavailable", "plugin worker crashed or stalled; restart is backed off"
            if state is _WorkerState.STARTING:
                return "starting", "plugin instance starting"
            if state is _WorkerState.FAILED:
                return "unavailable", str(worker.error)
            return "available", "adapter available"

    def failures(self, generation: Generation) -> int:
        with self._lock:
            worker = self._workers.get(generation)
            return worker.failures if worker is not None else 0

    @property
    def worker_process_ids(self) -> tuple[int, ...]:
        """Live owned workers for process diagnostics and proportional-memory measurement."""
        with self._lock:
            return tuple(
                worker.process.pid
                for worker in self._workers.values()
                if not worker.stopped
                and worker.process is not None
                and worker.process.pid is not None
            )

    def _fail(self, worker: _Worker, error: Exception) -> None:
        if worker.stopped:
            return
        worker.stopped = True
        worker.error = error
        worker.failures += 1
        worker.restart_at = monotonic() + min(
            300.0, self.limits.backoff * 2.0 ** min(worker.failures - 1, 12)
        )
        worker.ready.set()
        for call in worker.calls.values():
            # A call in flight may have taken effect; activation has none.
            call.error = error if call.method == "activate" else PluginCallInterrupted(str(error))
            call.completed_at = monotonic()
            call.on_late = None
            call.done.set()
        worker.calls.clear()
        worker.outgoing.put(None)
        if worker.process is not None and worker.connection is not None:
            reaper = Thread(
                target=self._stop_process,
                args=(worker.process, worker.connection),
                name="solarr-plugin-reap",
                daemon=True,
            )
            self._reapers = [thread for thread in self._reapers if thread.is_alive()]
            self._reapers.append(reaper)
            reaper.start()

    @staticmethod
    def _stop_process(process: BaseProcess, connection: Connection) -> None:
        try:
            if process.is_alive():
                process.terminate()
            process.join(0.25)
            if process.is_alive():
                process.kill()
                process.join(0.25)
            if not process.is_alive():
                process.close()
        finally:
            connection.close()

    def _supervise(self) -> None:
        while not self._stop.wait(0.025):
            with self._lock:
                now = monotonic()
                for worker in tuple(self._workers.values()):
                    if worker.stopped:
                        continue
                    calls = tuple(worker.calls.values())
                    expired = [call for call in calls if now >= call.deadline]
                    if (
                        ("activate" in worker.calls and expired)
                        or any(now >= call.deadline + self.limits.grace for call in expired)
                        or len(expired) >= POOLS[worker.kind]
                    ):
                        self._fail(
                            worker, PluginUnavailable("plugin restarted after stalled calls")
                        )

    def release(self, generation: Generation) -> None:
        with self._lock:
            worker = self._workers.pop(generation, None)
            if worker is not None:
                self._fail(worker, PluginUnavailable("plugin generation released"))

    def shutdown(self) -> None:
        with self._callbacks, self._lock:
            if self._closed:
                return
            self._closed = True
            workers = tuple(self._workers.values())
            for worker in workers:
                for call in worker.calls.values():
                    call.on_late = None
        until = monotonic() + self.limits.shutdown
        for worker in workers:
            for call in tuple(worker.calls.values()):
                call.done.wait(max(0.0, until - monotonic()))
        with self._lock:
            for worker in workers:
                self._fail(worker, PluginUnavailable("plugin channel stopped"))
            self._workers.clear()
        self._stop.set()
        reaped_by = monotonic() + 0.75
        for reaper in tuple(self._reapers):
            reaper.join(max(0.0, reaped_by - monotonic()))
        if self._monitor is not None:
            self._monitor.join(0.25)


def is_builtin_factory(factory: Factory) -> bool:
    """Whether a factory ships with Solarr rather than with a plugin distribution.

    Discovery decides: it imports a built-in in the host and hands back the
    factory itself, and inspects any other plugin in a child, handing back a
    ``FactoryReference``, even when that plugin's modules sit under
    ``solarr.``. So a reference is never a built-in.
    """

    if isinstance(factory, FactoryReference):
        return False
    module = getattr(factory, "__module__", "")
    return isinstance(module, str) and module.startswith("solarr.builtins.")


def _answered_error(name: str, message: str, *, activating: bool) -> Exception:
    """The host's error for one an adapter raised, from its ``error_frame``."""

    if name == TimeoutError.__name__:
        return TimeoutError(message)
    if activating and name == ValueError.__name__:
        return ConfigurationError(message)
    if not activating and name == ReleaseFetchError.__name__:
        return ReleaseFetchError(message)
    return ActivationError(f"{name}: {message}")


def _plugin_error(error: BaseException, *, activating: bool = False) -> Exception:
    """The error a worker's answer would have raised for this one (ADR-0067).

    Always a new one: the adapter's own keeps its frames alive, and with them
    whatever they had read, such as a whole torrent file.
    """

    return _answered_error(*error_frame(error), activating=activating)


@dataclass(slots=True)
class _Adapter:
    runtime: AdapterRuntime
    calls: dict[str, _Call] = field(default_factory=dict)
    #: Calls that ran past their deadline plus grace, where a worker would
    #: have been recycled; a call answering in time resets it.
    failures: int = 0


class ThreadPluginChannel:
    """Built-in adapters on host threads, each call bounded by its caller's deadline.

    Built-ins are Solarr's own HTTP adapters, and every request they make
    stops at the active deadline (``builtins._http``): the socket is shut at
    the deadline and a name lookup is waited on only until it. So a built-in
    needs no process to be bounded, and forty of them cost no forty workers. A call runs on its own
    thread, as in a worker, and the caller
    stops waiting at its deadline whatever the adapter does. The answer is
    checked against its declared type as a worker's would be.
    """

    asynchronous_startup = True

    def __init__(self, limits: ChannelLimits | None = None) -> None:
        self.limits = limits if limits is not None else ChannelLimits()
        self._lock = Lock()
        self._callbacks = Lock()
        self._adapters: dict[Generation, _Adapter] = {}
        self._starting: set[Generation] = set()
        #: Released while still starting: the activation discards its adapter.
        self._abandoned: set[Generation] = set()
        self._closed = False

    def activate(
        self, generation: Generation, factory: Factory, configuration: Mapping[str, str], kind: str
    ) -> None:
        with self._lock:
            if self._closed:
                raise PluginUnavailable("plugin channel stopped")
            if generation in self._adapters or generation in self._starting:
                raise ValueError("plugin generation already active")
            self._starting.add(generation)
        built: list[AdapterRuntime] = []
        failed: list[BaseException] = []

        def build() -> None:
            try:
                with call_deadline(self.limits.activation):
                    built.append(AdapterRuntime(factory(dict(configuration)), kind))
            except BaseException as error:  # noqa: BLE001 -- plugin containment boundary
                failed.append(error)

        builder = Thread(target=build, name=f"solarr-plugin-{generation.instance}", daemon=True)
        try:
            builder.start()
            builder.join(self.limits.activation)
        except BaseException:
            with self._lock:
                self._starting.discard(generation)
                self._abandoned.discard(generation)
            raise
        # One locked step from starting to active, so a release lands on one.
        with self._lock:
            self._starting.discard(generation)
            if generation in self._abandoned:
                self._abandoned.discard(generation)
                raise PluginUnavailable("plugin generation released")
            if builder.is_alive():
                raise TimeoutError("plugin activation deadline exceeded")
            if failed:
                error = failed[0]
                raise _plugin_error(error, activating=True)
            if self._closed:
                raise PluginUnavailable("plugin channel stopped")
            self._adapters[generation] = _Adapter(built[0])

    def call(
        self,
        generation: Generation,
        method: str,
        arguments: tuple[object, ...] = (),
        *,
        timeout: float | None = None,
        keywords: dict[str, object] | None = None,
        on_late: Callable[[object], None] | None = None,
    ) -> object:
        budget = self.limits.call if timeout is None else max(0.001, timeout)
        deadline = monotonic() + budget
        identifier = uuid4().hex
        with self._lock:
            adapter = self._adapters.get(generation)
            if (
                self._closed
                or generation in self._abandoned
                or (adapter is None and generation not in self._starting)
            ):
                raise PluginUnavailable("plugin generation released")
            if adapter is None:
                raise PluginStarting("plugin instance starting")
            if len(adapter.calls) >= POOLS[adapter.runtime.kind]:
                raise PluginUnavailable("plugin has no available call slots")
            call = _Call(deadline, method, on_late)
            adapter.calls[identifier] = call
        try:
            Thread(
                target=self._run,
                args=(generation, adapter, identifier, call, arguments, keywords or {}),
                name=f"solarr-plugin-{generation.instance}",
                daemon=True,
            ).start()
        except BaseException:
            with self._lock:
                adapter.calls.pop(identifier, None)
            raise
        if not call.done.wait(max(0.0, deadline - monotonic())):
            with self._lock:
                call.expired = True
            raise TimeoutError("plugin call deadline exceeded")
        if call.late():
            # The runner owns late callbacks, including the boundary race.
            raise TimeoutError("plugin call deadline exceeded")
        if call.error is not None:
            raise call.error
        return call.value

    def _run(
        self,
        generation: Generation,
        adapter: _Adapter,
        identifier: str,
        call: _Call,
        arguments: tuple[object, ...],
        keywords: dict[str, object],
    ) -> None:
        kind = adapter.runtime.kind
        value: object = None
        error: Exception | None = None
        # What is left of the caller's deadline, not a fresh budget from now.
        budget = max(0.001, call.deadline - monotonic())
        try:
            with call_deadline(budget):
                answer = adapter.runtime.invoke(call.method, arguments, keywords, budget)
        except BaseException as raised:  # noqa: BLE001 -- plugin containment boundary
            error = _plugin_error(raised)
        else:
            try:
                encoded = encode_result(kind, call.method, answer)
                if len(encoded.encode()) > MAX_FRAME_BYTES:
                    raise ValueError("plugin result exceeds 16 MiB")
            except Exception:  # noqa: BLE001 -- a bad answer fails its call, as in a worker
                error = ActivationError("PluginError: invalid or oversized plugin result")
            else:
                try:
                    value = decode_result(kind, call.method, encoded)
                except Exception as invalid:  # noqa: BLE001 -- result validation is a call error
                    error = invalid
        with self._lock:
            adapter.calls.pop(identifier, None)
            call.value, call.error = value, error
            call.completed_at = monotonic()
            late = call.late()
            if not late and error is None:
                adapter.failures = 0
            elif call.completed_at >= call.deadline + self.limits.grace:
                adapter.failures += 1
            current = self._adapters.get(generation) is adapter and not self._closed
            callback = call.on_late if late and error is None and current else None
            call.done.set()
        if late:
            logger.debug("dropped late plugin answer for %s", generation.instance)
        if callback is not None:
            with self._callbacks:
                if not self._closed and self._adapters.get(generation) is adapter:
                    try:
                        callback(value)
                    except Exception:
                        logger.exception("could not persist a late download result")

    def release(self, generation: Generation) -> None:
        with self._lock:
            if generation in self._starting:
                self._abandoned.add(generation)
            adapter = self._adapters.pop(generation, None)
            if adapter is not None:
                for call in adapter.calls.values():
                    call.on_late = None

    def status(self, generation: Generation) -> tuple[str, str]:
        with self._lock:
            if (
                self._closed
                or generation in self._abandoned
                or (generation not in self._adapters and generation not in self._starting)
            ):
                return "unavailable", "plugin generation released"
            if generation not in self._adapters:
                return "starting", "plugin instance starting"
            return "available", "adapter available"

    def failures(self, generation: Generation) -> int:
        with self._lock:
            adapter = self._adapters.get(generation)
            if adapter is None:
                return 0
            # A call that never returns counts once it is past its grace.
            cutoff = monotonic() - self.limits.grace
            return adapter.failures + sum(
                1 for call in adapter.calls.values() if call.deadline <= cutoff
            )

    def shutdown(self) -> None:
        with self._callbacks, self._lock:
            if self._closed:
                return
            self._closed = True
            calls = tuple(
                call for adapter in self._adapters.values() for call in adapter.calls.values()
            )
            for call in calls:
                call.on_late = None
        until = monotonic() + self.limits.shutdown
        for call in calls:
            call.done.wait(max(0.0, until - monotonic()))
        with self._lock:
            self._adapters.clear()
            self._starting.clear()
            self._abandoned.clear()


class HostPluginChannel:
    """Built-ins on host threads, every other plugin in its own worker.

    A plugin from another distribution is code the host does not know to be
    bounded, so it keeps ADR-0067's supervised worker. The worker channel is
    created on the first such activation: a host running only built-ins starts
    no forkserver and no worker.
    """

    asynchronous_startup = True

    def __init__(
        self,
        limits: ChannelLimits | None = None,
        *,
        workers: Callable[[ChannelLimits], PluginChannel] = ProcessPluginChannel,
    ) -> None:
        self.limits = limits if limits is not None else ChannelLimits()
        self._builtins = ThreadPluginChannel(self.limits)
        self._new_workers = workers
        self._workers: PluginChannel | None = None
        self._routes: dict[Generation, PluginChannel] = {}
        self._lock = Lock()
        self._closed = False

    def _route(self, generation: Generation) -> PluginChannel:
        with self._lock:
            return self._routes.get(generation, self._builtins)

    def activate(
        self, generation: Generation, factory: Factory, configuration: Mapping[str, str], kind: str
    ) -> None:
        with self._lock:
            if self._closed:
                raise PluginUnavailable("plugin channel stopped")
            if is_builtin_factory(factory):
                channel: PluginChannel = self._builtins
            else:
                if self._workers is None:
                    self._workers = self._new_workers(self.limits)
                channel = self._workers
            self._routes[generation] = channel
        try:
            channel.activate(generation, factory, configuration, kind)
        except BaseException:
            with self._lock:
                if self._routes.get(generation) is channel:
                    del self._routes[generation]
            raise

    def call(
        self,
        generation: Generation,
        method: str,
        arguments: tuple[object, ...] = (),
        *,
        timeout: float | None = None,
        keywords: dict[str, object] | None = None,
        on_late: Callable[[object], None] | None = None,
    ) -> object:
        return self._route(generation).call(
            generation, method, arguments, timeout=timeout, keywords=keywords, on_late=on_late
        )

    def release(self, generation: Generation) -> None:
        with self._lock:
            channel = self._routes.pop(generation, None)
        # A generation with no route is released again after its activation
        # (lifecycle ``adopt``); the built-ins treat it as a no-op.
        (channel if channel is not None else self._builtins).release(generation)

    def status(self, generation: Generation) -> tuple[str, str]:
        return self._route(generation).status(generation)

    def failures(self, generation: Generation) -> int:
        return self._route(generation).failures(generation)

    @property
    def worker_process_ids(self) -> tuple[int, ...]:
        """Live plugin workers; none while only built-ins run."""

        workers = self._workers
        return workers.worker_process_ids if isinstance(workers, ProcessPluginChannel) else ()

    def shutdown(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            workers = self._workers
            self._routes.clear()
        self._builtins.shutdown()
        if workers is not None:
            workers.shutdown()


@dataclass(frozen=True, slots=True)
class ScriptedCall:
    generation: Generation
    method: str
    arguments: tuple[object, ...]
    timeout: float
    keywords: Mapping[str, object]
    proceed: Callable[[], object]
    on_late: Callable[[object], None] | None


class ScriptedPluginChannel(InProcessPluginChannel):
    """Per-channel outcomes for controlled I/O, without replacing service methods."""

    def __init__(self, limits: ChannelLimits | None = None) -> None:
        super().__init__(limits)
        self.scripts: dict[tuple[str, str], Callable[[ScriptedCall], object]] = {}

    @override
    def call(
        self,
        generation: Generation,
        method: str,
        arguments: tuple[object, ...] = (),
        *,
        timeout: float | None = None,
        keywords: dict[str, object] | None = None,
        on_late: Callable[[object], None] | None = None,
    ) -> object:
        parent = super().call

        def proceed() -> object:
            return parent(
                generation, method, arguments, timeout=timeout, keywords=keywords, on_late=on_late
            )

        handler = self.scripts.get((generation.instance, method), self.scripts.get(("*", method)))
        if handler is None:
            return proceed()
        return handler(
            ScriptedCall(
                generation,
                method,
                arguments,
                timeout or self.limits.call,
                keywords or {},
                proceed,
                on_late,
            )
        )
