"""Transport-independent lifecycle and dispatch for configured Notifier instances."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import override

from solarr.host import WriteCoordinator
from solarr.plugins.channel import PluginChannel
from solarr.plugins.lifecycle import InstanceStatus, PluginInstanceService
from solarr.plugins.registry import ActivationError, PluginRegistry
from solarr.storage.plugins import PluginInstanceStore
from solarr_plugin_api import (
    ImportNotificationPayload,
    NotificationEvent,
    NotificationSubjectKind,
    Notifier,
)

__all__ = ["InstanceStatus", "NotifierService"]

logger = logging.getLogger(__name__)

#: The subject kinds every notifier has had since the contract began.
_EVERY_NOTIFIER = frozenset({NotificationSubjectKind.MOVIE, NotificationSubjectKind.SERIES})


def _required_capabilities(event: NotificationEvent) -> frozenset[str]:
    payload = event.payload
    if (
        isinstance(payload, ImportNotificationPayload)
        and payload.subject.kind not in _EVERY_NOTIFIER
    ):
        return frozenset({"notify", payload.subject.kind.value})
    return frozenset({"notify"})


class NotifierService(PluginInstanceService[Notifier]):
    def __init__(
        self,
        registry: PluginRegistry[Notifier],
        store: PluginInstanceStore,
        writes: WriteCoordinator,
        *,
        channel: PluginChannel | None = None,
    ) -> None:
        super().__init__(registry, store, writes, kind_label="notifier", channel=channel)
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="solarr-notifier")

    def send(self, key: str, event: NotificationEvent) -> None:
        try:
            self._call(key, "notify", (event,))
        except Exception as error:  # noqa: BLE001 -- plugins cannot escape the host lifecycle boundary
            raise ActivationError(self._failure(key, "notification delivery", error)) from None

    def broadcast(self, event: NotificationEvent) -> tuple[str, ...]:
        """Deliver to each enabled configured notifier and return its instance keys."""

        keys = self.capable_keys(_required_capabilities(event))
        delivered: list[str] = []
        for key in keys:
            selection = self._store.get(key).notification_events
            if selection is not None and event.event_type not in selection:
                continue
            try:
                self.send(key, event)
            except ActivationError as error:
                # The message names the notifier and its reason; a traceback
                # of the boundary's re-raise would say nothing more.
                logger.warning("%s", error)
                continue
            delivered.append(key)
        return tuple(delivered)

    def dispatch(self, event: NotificationEvent) -> None:
        """Queue best-effort delivery without delaying the committed host action."""

        self._executor.submit(self.broadcast, event)

    @override
    def shutdown(self) -> None:
        """Stop accepting deliveries and finish work already queued."""

        self.drain_deliveries()
        super().shutdown()

    def drain_deliveries(self) -> None:
        self._executor.shutdown(wait=True)
