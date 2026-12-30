"""How this host writes a moment in time, whichever transport or report carries it."""

from __future__ import annotations

from datetime import UTC, datetime

__all__ = ["format_instant"]


def format_instant(value: datetime) -> str:
    """One UTC instant as ``2026-08-22T13:13:10Z``.

    The trailing ``Z`` rather than ``+00:00``: it is what every consumer of
    these timestamps writes, and the two spellings of one instant would
    otherwise depend on which transport produced it. Second resolution, which
    is the resolution the ecosystem renders these at.
    """

    return value.astimezone(UTC).replace(microsecond=0, tzinfo=None).isoformat() + "Z"
