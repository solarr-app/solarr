"""Plugin discovery and host-owned lifecycle."""

from .registry import (
    ActivationError,
    ConfigurationError,
    HostPlugins,
    PluginDiagnostic,
    PluginRegistry,
    discover_download_clients,
    discover_indexers,
    discover_media_servers,
    discover_metadata_providers,
    discover_notifiers,
)

__all__ = [
    "ActivationError",
    "ConfigurationError",
    "HostPlugins",
    "PluginDiagnostic",
    "PluginRegistry",
    "discover_download_clients",
    "discover_indexers",
    "discover_media_servers",
    "discover_metadata_providers",
    "discover_notifiers",
]
