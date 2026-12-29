"""When an incomplete item is fetched again as a whole (ADR-0091, "Automatic repair").

An item that lost some of its files is searched like a missing one, and a
release no worse than what is left may replace it. That waits until the files
have been gone for ``REPAIR_AFTER``, and the disk is asked again right before a
search: a drive that was away for a while must not start a download.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from solarr.acquisition_contract import AcquirableModule
from solarr.files import ItemFile
from solarr.log_text import strip_urls
from solarr.media import ImportVerifyingModule, LibraryTarget, MediaItem
from solarr_plugin_api import MetadataResult

if TYPE_CHECKING:
    from solarr.missing_files import ScanOutcome

__all__ = ["REPAIR_AFTER", "IncompleteCheck", "repair_due", "replacement_checkable"]

logger = logging.getLogger(__name__)

#: How long files must have been missing before anything is downloaded for them.
REPAIR_AFTER = timedelta(days=1)


def repair_due(item_file: ItemFile, now: datetime) -> bool:
    """Whether some of the item's files have been missing for long enough."""

    since = item_file.incomplete_since
    return since is not None and now - since >= REPAIR_AFTER


def replacement_checkable(
    module: AcquirableModule, items: tuple[MediaItem, ...], metadata: MetadataResult | None
) -> bool:
    """Whether an import could show a download to be the whole of ``items``.

    A module that verifies downloads holds one that would replace files when
    the runtime is not on record and a present file cannot be measured, which
    a missing one never can (ADR-0092). Such a download would only sit there.
    """

    return not isinstance(module, ImportVerifyingModule) or bool(
        module.runtime_minutes(items, metadata)
    )


@dataclass(frozen=True, slots=True)
class IncompleteCheck:
    """What the automatic passes ask before they search for an incomplete item."""

    scan: Callable[[LibraryTarget], ScanOutcome]
    module_for: Callable[[str], AcquirableModule | None]
    metadata_for: Callable[[LibraryTarget], MetadataResult | None]
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def due(self, item_file: ItemFile) -> bool:
        return repair_due(item_file, self.clock())

    def looked_at(self, target: LibraryTarget) -> bool:
        """Bring the title's records up to date with the disk; whether that could be done."""

        try:
            skipped = self.scan(target).skipped
        except Exception as error:  # noqa: BLE001 -- one title never ends the pass
            skipped = strip_urls(str(error))
        if skipped is not None:
            logger.info(
                "%s/%s is incomplete and not searched for: %s", target.owner, target.key, skipped
            )
        return skipped is None

    def checkable(self, item: MediaItem) -> bool:
        module = self.module_for(item.target.owner)
        if module is None:
            return False
        if replacement_checkable(module, (item,), self.metadata_for(item.target)):
            return True
        logger.info(
            "%s of %s/%s is incomplete and not searched for: its runtime is unknown, "
            "so a replacement could not be checked",
            item.key,
            item.target.owner,
            item.target.key,
        )
        return False
