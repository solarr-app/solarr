"""What a failed invocation raises, for ``solarr_cli`` and the host's commands alike."""

from __future__ import annotations


class CliUsageError(Exception):
    pass


class NoAnswer(CliUsageError):
    """The host did not answer at all, which a read can outlast and a refusal cannot."""
