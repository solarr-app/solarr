"""Bounded replacement searches after a completed download is blocked (ADR-0046)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta

from solarr.acquisition.blocklist import IMPORT_FAILURE_PREFIX, BlocklistEntry
from solarr.acquisition.search_operations import SearchBusyError, SearchOperation
from solarr.acquisition.service import AcquisitionService
from solarr.acquisition.upgrades import UpgradeService
from solarr.files.item_state import live_items
from solarr.media import LibraryTarget

logger = logging.getLogger(__name__)
_WINDOW = timedelta(hours=24)
_LIMIT = 2


def search_replacement(
    failure: BlocklistEntry,
    blocks_for: Callable[[LibraryTarget], tuple[BlocklistEntry, ...]],
    upgrades: UpgradeService,
    acquisitions: AcquisitionService,
    submit: Callable[[LibraryTarget, tuple[str, ...]], SearchOperation],
) -> None:
    target = failure.target
    recent = [
        entry
        for entry in blocks_for(target)
        if entry.created >= failure.created - _WINDOW
        and entry.reason.startswith(IMPORT_FAILURE_PREFIX)
    ]
    # A concurrent unblock may have removed the new entry.
    if not any(entry.id == failure.id for entry in recent):
        return
    if len(recent) > _LIMIT:
        logger.warning(
            "replacement search skipped for download %s: target reached its limit of "
            "%d import failures in 24 hours",
            failure.acquisition_id,
            _LIMIT,
        )
        return
    live = live_items(acquisitions.live())
    unmet = {
        item.item_key
        for item in upgrades.searchable(target)
        if item.upgradable and (target, item.item_key) not in live
    }
    items = tuple(item for item in failure.item_keys if item in unmet)
    if not items:
        return
    try:
        submit(target, items)
    except SearchBusyError:
        logger.info(
            "replacement search skipped for download %s: search scope is busy",
            failure.acquisition_id,
        )
