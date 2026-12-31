"""Configured media-server instances and their sanitized activity boundary."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import cast
from urllib.parse import urlencode

from solarr.host import WriteCoordinator
from solarr.plugins.channel import PluginChannel
from solarr.plugins.lifecycle import InstanceStatus, PluginInstanceService
from solarr.plugins.registry import ActivationError, PluginRegistry
from solarr.storage.plugins import PluginInstanceStore
from solarr_plugin_api import (
    ActivitySnapshot,
    MediaServer,
    MediaServerUser,
    QuickConnectChallenge,
    QuickConnectState,
)

logger = logging.getLogger(__name__)


class MediaServerUnreachable(RuntimeError):
    """A media server could not be contacted to verify a user or list accounts."""

    def __init__(self, message: str, *, server_name: str | None = None) -> None:
        super().__init__(message)
        self.server_name = server_name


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

    def auth_keys(self) -> tuple[str, ...]:
        """Enabled, running media servers that support user authentication."""

        return self.capable_keys(frozenset({"user-auth"}))

    def auth_sources(self) -> tuple[InstanceStatus, ...]:
        """All saved media servers whose plugin declares ``user-auth``."""

        sources: list[InstanceStatus] = []
        for status in self.list():
            try:
                manifest = self._registry.manifest(status.instance.plugin_id)
            except LookupError:
                continue
            if "user-auth" in manifest.capabilities:
                sources.append(status)
        return tuple(sources)

    def is_auth_capable(self, key: str) -> bool:
        """Whether ``key`` is an enabled, saved server declaring ``user-auth``."""

        try:
            instance = self._store.get(key)
            if not instance.enabled:
                return False
            return "user-auth" in self._registry.manifest(instance.plugin_id).capabilities
        except LookupError:
            return False

    def supports_quick_connect(self, key: str) -> bool:
        """Whether ``key`` declares both ``user-auth`` and ``quick-connect``."""

        try:
            instance = self._store.get(key)
            capabilities = self._registry.manifest(instance.plugin_id).capabilities
            return {"user-auth", "quick-connect"} <= capabilities
        except LookupError:
            return False

    def plugin_display_name(self, plugin_id: str) -> str:
        try:
            return self._registry.manifest(plugin_id).display_name or plugin_id
        except LookupError:
            return plugin_id

    def _require_capability(self, key: str, capability: str) -> tuple[str, str, dict[str, str]]:
        instance = self._store.get(key)
        capabilities = self._registry.manifest(instance.plugin_id).capabilities
        if capability not in capabilities:
            raise ValueError(f"media server {instance.name!r} does not support {capability}")
        if not instance.enabled:
            raise MediaServerUnreachable(f"{instance.name} is disabled", server_name=instance.name)
        return instance.name, instance.plugin_id, dict(instance.configuration)

    def _auth_call(
        self,
        key: str,
        capability: str,
        method: str,
        arguments: tuple[object, ...] = (),
        *,
        hidden: tuple[str, ...] = (),
    ) -> object:
        name, plugin_id, configuration = self._require_capability(key, capability)
        try:
            return self._call(key, method, arguments, timeout=self._channel.limits.auth)
        except Exception as error:  # noqa: BLE001 -- keep plugins behind a redacted boundary
            detail = self._describe(plugin_id, configuration, error, hidden=hidden)
            logger.warning("media server %r %s failed: %s", name, method, detail)
            raise MediaServerUnreachable(f"Could not reach {name}.", server_name=name) from None

    def list_users(self, key: str) -> tuple[MediaServerUser, ...]:
        """List every user account on ``key``, including disabled ones."""

        result = self._auth_call(key, "user-auth", "list_users")
        if not isinstance(result, tuple):
            raise MediaServerUnreachable(
                f"Could not reach {self.display_name(key)}.",
                server_name=self.display_name(key),
            )
        return cast(tuple[MediaServerUser, ...], result)

    def authenticate_user(self, key: str, username: str, password: str) -> MediaServerUser | None:
        """Verify credentials against ``key``; redacts ``password`` from any failure."""

        result = self._auth_call(
            key,
            "user-auth",
            "authenticate_user",
            (username, password),
            hidden=(password,) if password else (),
        )
        if result is not None and not isinstance(result, MediaServerUser):
            raise MediaServerUnreachable(
                f"Could not reach {self.display_name(key)}.",
                server_name=self.display_name(key),
            )
        return result

    def quick_connect_enabled(self, key: str) -> bool:
        result = self._auth_call(key, "quick-connect", "quick_connect_enabled")
        if not isinstance(result, bool):
            raise MediaServerUnreachable(
                f"Could not reach {self.display_name(key)}.",
                server_name=self.display_name(key),
            )
        return result

    def start_quick_connect(self, key: str) -> QuickConnectChallenge:
        result = self._auth_call(key, "quick-connect", "start_quick_connect")
        if not isinstance(result, QuickConnectChallenge):
            raise MediaServerUnreachable(
                f"Could not reach {self.display_name(key)}.",
                server_name=self.display_name(key),
            )
        return result

    def check_quick_connect(self, key: str, secret: str) -> QuickConnectState:
        result = self._auth_call(
            key,
            "quick-connect",
            "check_quick_connect",
            (secret,),
            hidden=(secret, urlencode({"secret": secret})) if secret else (),
        )
        if result not in ("pending", "authenticated", "expired"):
            raise MediaServerUnreachable(
                f"Could not reach {self.display_name(key)}.",
                server_name=self.display_name(key),
            )
        return cast(QuickConnectState, result)

    def complete_quick_connect(self, key: str, secret: str) -> MediaServerUser | None:
        result = self._auth_call(
            key,
            "quick-connect",
            "complete_quick_connect",
            (secret,),
            hidden=(secret,) if secret else (),
        )
        if result is not None and not isinstance(result, MediaServerUser):
            raise MediaServerUnreachable(
                f"Could not reach {self.display_name(key)}.",
                server_name=self.display_name(key),
            )
        return result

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
