"""Owned process boundary for synchronous automatic-search plugin calls."""

from __future__ import annotations

import logging
import pickle
from collections.abc import Callable
from contextlib import suppress
from multiprocessing import get_context
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from queue import Empty, Queue
from threading import Thread
from time import monotonic
from typing import Protocol, cast

_MAX_RESULT_BYTES = 16 * 1024 * 1024
logger = logging.getLogger(__name__)


class _Receiver(Protocol):
    def recv_bytes(self, maxlength: int | None = None) -> bytes: ...


def call_with_timeout[T](
    adapter: object,
    method: str,
    arguments: tuple[object, ...],
    timeout: float,
    *,
    keyword_arguments: dict[str, object] | None = None,
    on_late: Callable[[T], None] | None = None,
) -> T:
    """Run one serializable plugin call with a deadline and bounded cleanup."""

    deadline = monotonic() + max(0.001, timeout)
    try:
        pickle.dumps((adapter, method, arguments, keyword_arguments))
    except Exception as error:
        raise TypeError("deadline-aware plugin state is not serializable") from error
    if monotonic() >= deadline:
        raise TimeoutError("external call deadline exceeded")
    context = get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(
        target=_invoke,
        args=(send, adapter, method, arguments, keyword_arguments or {}),
        name="solarr-adapter-call",
        daemon=True,
    )
    started = False
    reader: Thread | None = None
    answers: Queue[tuple[bool, object]] = Queue(maxsize=1)
    try:
        process.start()
        started = True
        send.close()
        reader = Thread(target=_read, args=(receive, answers), daemon=True)
        reader.start()
        try:
            received, result = answers.get(timeout=max(0.001, deadline - monotonic()))
        except Empty:
            if on_late is not None:
                try:
                    received, result = answers.get(timeout=0.25)
                except Empty:
                    pass
                else:
                    if received:
                        succeeded, value = cast(tuple[bool, object], result)
                        if succeeded:
                            try:
                                on_late(cast(T, value))
                            except Exception:
                                logger.exception("could not persist a late download result")
            raise TimeoutError("external call deadline exceeded") from None
        if not received:
            error = cast(BaseException, result)
            raise RuntimeError("deadline-aware plugin process exited without a result") from error
        succeeded, value = cast(tuple[bool, object], result)
    finally:
        send.close()
        if started:
            _stop(process)
        if reader is not None:
            reader.join(timeout=0.25)
        receive.close()
        with suppress(ValueError):
            process.close()
    if not succeeded:
        name, message = cast(tuple[str, str], value)
        if name == "TimeoutError":
            raise TimeoutError(message)
        raise RuntimeError(f"{name}: {message}")
    return cast(T, value)


def _receive(connection: _Receiver) -> tuple[bool, object]:
    payload = connection.recv_bytes(maxlength=_MAX_RESULT_BYTES)
    value = pickle.loads(payload)
    if not isinstance(value, tuple):
        raise TypeError("deadline-aware plugin returned an invalid result frame")
    result = cast(tuple[object, ...], value)
    if len(result) != 2 or not isinstance(result[0], bool):
        raise RuntimeError("deadline-aware plugin returned an invalid result frame")
    return cast(tuple[bool, object], result)


def _read(connection: _Receiver, answers: Queue[tuple[bool, object]]) -> None:
    try:
        answers.put((True, _receive(connection)))
    except BaseException as error:  # noqa: BLE001 -- process transport containment boundary
        answers.put((False, error))


def _stop(process: BaseProcess) -> None:
    process.join(timeout=0.25)
    if process.is_alive():
        process.terminate()
        process.join(timeout=0.25)
    if process.is_alive():
        process.kill()
        process.join(timeout=0.25)


def _invoke(
    connection: Connection,
    adapter: object,
    method: str,
    arguments: tuple[object, ...],
    keyword_arguments: dict[str, object],
) -> None:
    try:
        try:
            operation = cast(Callable[..., object], getattr(adapter, method))
            payload = pickle.dumps((True, operation(*arguments, **keyword_arguments)))
        except BaseException as error:  # noqa: BLE001 -- plugin process containment boundary
            payload = pickle.dumps((False, (type(error).__name__, str(error))))
        if len(payload) > _MAX_RESULT_BYTES:
            payload = pickle.dumps((False, ("ValueError", "plugin result exceeds 16 MiB")))
        # The parent stops reading once a call is past its deadline or abandoned
        # (or the server itself stopped), so a late result is dropped quietly.
        with suppress(BrokenPipeError, ConnectionResetError):
            connection.send_bytes(payload)
    finally:
        connection.close()
