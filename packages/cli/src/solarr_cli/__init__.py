"""The ``solarr`` command-line client. Imports nothing from the Solarr application."""

from __future__ import annotations

from solarr_cli.app import main, run
from solarr_cli.errors import CliUsageError
from solarr_cli.hosting import Host, Local

try:
    from solarr_cli._version import __version__
except ImportError:  # a source tree that was never built: no tag to read
    __version__ = "0.0.0"

__all__ = ["CliUsageError", "Host", "Local", "__version__", "main", "run"]
