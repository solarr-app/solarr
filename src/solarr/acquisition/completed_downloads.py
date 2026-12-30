"""Opt-in removal of imported transfers the client is finished with (ADR-0071 Decision 5).

Upstream's *Remove Completed*, as one host setting: each download monitor pass
lists every client an imported entry is bound to, once, and removes each
imported transfer the client reports finished (``seed_goal_met``) with its
data. The goal is the client's own: a torrent stopped at its share limit, a
completed Usenet job. Removal goes through the same guards as a person's.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from solarr.log_text import strip_urls
from solarr.system.diagnostics import SettingValues
from solarr_plugin_api import DownloadState, DownloadStatus

__all__ = [
    "CompletedDownloadConfiguration",
    "CompletedDownloadSettings",
    "CompletedDownloads",
]

logger = logging.getLogger(__name__)

REMOVE_SETTING = "completed_downloads.remove"


@dataclass(frozen=True, slots=True)
class CompletedDownloadConfiguration:
    remove: bool


class CompletedDownloadSettings:
    """The saved setting; unsaved or unreadable is off, as upstream's default."""

    def __init__(self, settings: SettingValues) -> None:
        self._settings = settings

    def current(self) -> CompletedDownloadConfiguration:
        return CompletedDownloadConfiguration(self._settings.get(REMOVE_SETTING) == "true")

    def update(
        self, configuration: CompletedDownloadConfiguration
    ) -> CompletedDownloadConfiguration:
        self._settings.set(REMOVE_SETTING, "true" if configuration.remove else "false")
        logger.info(
            "removing finished downloads after import %s",
            "on" if configuration.remove else "off",
        )
        return configuration


class FinishedTransfers(Protocol):
    def imported_transfer_keys(self) -> tuple[tuple[str, str], ...]: ...

    def client_transfers(self, client: str) -> tuple[DownloadStatus, ...] | None: ...

    def remove_finished_transfer(
        self, client: str, handle: str, *, require_imported: bool = False
    ) -> str: ...


class CompletedDownloads:
    """One monitor pass's removal of finished imported transfers."""

    def __init__(
        self,
        settings: CompletedDownloadSettings,
        transfers: FinishedTransfers,
    ) -> None:
        self._settings = settings
        self._transfers = transfers
        # Clients whose listing failed or is unscoped, warned about once per
        # episode rather than every minute.
        self._unlistable: set[str] = set()
        # The last refusal per transfer, so a guard that holds pass after pass
        # is said once.
        self._refused: dict[tuple[str, str], str] = {}

    def settle(self) -> None:
        if not self._settings.current().remove:
            self._unlistable.clear()
            self._refused.clear()
            return
        imported = set(self._transfers.imported_transfer_keys())
        unlistable: set[str] = set()
        refused: dict[tuple[str, str], str] = {}
        for client in sorted({client for client, _ in imported}):
            try:
                listed = self._transfers.client_transfers(client)
            except Exception as error:  # noqa: BLE001 -- one client never stops the pass
                unlistable.add(client)
                if client not in self._unlistable:
                    logger.warning(
                        "could not list download client %s to remove finished downloads: %s",
                        client,
                        strip_urls(str(error)) or type(error).__name__,
                    )
                continue
            if listed is None:
                unlistable.add(client)
                if client not in self._unlistable:
                    logger.warning(
                        "download client %s cannot say which transfers are its own (no"
                        " category set, or no listing); finished downloads are left in it",
                        client,
                    )
                continue
            for status in listed:
                key = (client, status.handle.id)
                if (
                    key not in imported
                    or status.state is not DownloadState.COMPLETED
                    or status.seed_goal_met is not True
                ):
                    continue
                reason = self._transfers.remove_finished_transfer(
                    client, status.handle.id, require_imported=True
                )
                if not reason:
                    logger.info(
                        "removed finished download %s from client %s with its data",
                        status.telemetry.name if status.telemetry else status.handle.id,
                        client,
                    )
                    continue
                refused[key] = reason
                if self._refused.get(key) != reason:
                    logger.warning(
                        "finished download %s on client %s was not removed: %s",
                        status.handle.id,
                        client,
                        strip_urls(reason),
                    )
        self._unlistable = unlistable
        self._refused = refused
