"""Solarr — unified TV and movie management, *arr-ecosystem compatible."""

try:
    from solarr._version import __version__
except ImportError:  # a source tree that was never built: no tag to read
    __version__ = "0.0.0"
