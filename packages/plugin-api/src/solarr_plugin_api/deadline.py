"""The host's deadline for the plugin call running in this context.

The host bounds every call it makes into an adapter (ADR-0067). An adapter
that reads the deadline can stop its own work there, rather than leave the
host to stop waiting on it: a built-in shuts its socket at the deadline.
"""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic

_DEADLINE: ContextVar[float | None] = ContextVar("solarr_call_deadline", default=None)


@contextmanager
def call_deadline(timeout: float) -> Generator[None]:
    """Bound the work in this context to ``timeout`` seconds from now.

    A deadline set inside another never outlasts it.
    """

    deadline = monotonic() + max(0.001, timeout)
    enclosing = _DEADLINE.get()
    token = _DEADLINE.set(deadline if enclosing is None else min(deadline, enclosing))
    try:
        yield
    finally:
        _DEADLINE.reset(token)


def deadline_remaining() -> float | None:
    """Seconds left before the deadline (0 or less once passed), or None without one."""

    deadline = _DEADLINE.get()
    return None if deadline is None else deadline - monotonic()
