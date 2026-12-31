"""Configured media-server instances and their sanitized activity boundary."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import cast

from solarr.host import WriteCoordinator
from solarr.plugins.channel import PluginChannel
from solarr.plugins.lifecycle import PluginInstanceService
from solarr.plugins.registry import ActivationError, PluginRegistry
from solarr.storage.plugins import PluginInstanceStore
from solarr_plugin_api import ActivitySnapshot, MediaServer

logger = logging.getLogger(__name__)


class MediaServerService(PluginInstanceService[MediaServer]):
    def __init__(
        self,
        registry: PluginRegistry[MediaServer],
        store: PluginInstanceStore,
        writes: WriteCoordinator,
        *,
        channel: PluginChannel | None = None,
    ) -> None:
        super().__init__(registry, store, writes, kind_label="media server", channel=channel)

    def capabilities(self, key: str) -> frozenset[str]:
        """What the manifest of the server's plugin names, its kinds among them."""

        return self._registry.manifest(self._store.get(key).plugin_id).capabilities

    def snapshot(self, key: str) -> ActivitySnapshot:
        # Read before the call: redaction must use the configuration the
        # adapter ran with, and a connector removed mid-scan must not mask
        # the failure.
        instance = self._store.get(key)
        try:
            snapshot = self._call(key, "snapshot", timeout=self._channel.limits.snapshot)
        except Exception as error:  # noqa: BLE001 -- trusted plugins stay behind a sanitized boundary
            # The scan receipt keeps only the generic message; the log keeps
            # the cause, redacted with the configuration the adapter ran with,
            # so a failing scan can be diagnosed.
            detail = self._describe(instance.plugin_id, instance.configuration, error)
            logger.warning("media server %r snapshot failed: %s", instance.name, detail)
            raise RuntimeError("media server snapshot failed") from None
        if not isinstance(snapshot, ActivitySnapshot):
            raise TypeError("media server snapshot failed")
        return snapshot

    def update_keys(self, kind: str) -> tuple[str, ...]:
        """The running servers that take library updates for titles of ``kind``."""

        return self.capable_keys(frozenset({"library-update", kind}))

    def update_library(self, key: str, paths: tuple[str, ...]) -> tuple[str, ...]:
        """The paths the server could not take now, to ask about again later.

        A connection removed or switched off since has nothing left to take.
        """

        try:
            if not self._store.get(key).enabled:
                return ()
        except LookupError:
            return ()
        try:
            return cast(tuple[str, ...], self._call(key, "update_library", (paths,)))
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            raise ActivationError(self._failure(key, "library update", error)) from None

    def identity(self, key: str) -> str:
        """Opaque configuration stamp for invalidating cleanup scan receipts."""

        self._generation(key)
        instance = self._store.get(key)
        manifest = self._registry.manifest(instance.plugin_id)
        payload = json.dumps(
            {
                "plugin_id": instance.plugin_id,
                "contract_version": manifest.contract_version,
                "implementation_version": manifest.implementation_version,
                "config_schema_version": instance.config_schema_version,
                "enabled": instance.enabled,
                "configuration": dict(instance.configuration),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        return hashlib.sha256(payload).hexdigest()
