"""The single in-process path for live SQLite mutations."""

from __future__ import annotations

from collections.abc import Callable
from threading import RLock

from solarr.transaction import write_scope


class WriteCoordinator:
    """Serializes live mutations, including composite ones, each one transaction.

    The lock is reentrant so a module that owns several stores can run one
    critical section over all of them without either bypassing the coordinator
    or deadlocking against the per-store writes it delegates to.
    """

    def __init__(self) -> None:
        self._lock = RLock()
        self._before_commit: list[Callable[[], None]] = []

    def on_before_commit(self, callback: Callable[[], None]) -> None:
        """Register a hook that runs inside the active write transaction right before commit."""

        self._before_commit.append(callback)

    def _run_before_commit(self) -> None:
        for callback in self._before_commit:
            callback()

    def run[ResultT](self, operation: Callable[[], ResultT]) -> ResultT:
        before_commit = self._run_before_commit if self._before_commit else None
        with self._lock, write_scope(before_commit=before_commit):
            return operation()
