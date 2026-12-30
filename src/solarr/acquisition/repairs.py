"""When an incomplete item is fetched again as a whole (ADR-0091, "Automatic repair").

An item that lost some of its files is searched like a missing one, and a
release no worse than what is left may replace it. That waits until the files
have been gone for ``REPAIR_AFTER``, and the disk is asked again right before a
search: a drive that was away for a while must not start a download.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from solarr.acquisition.contract import AcquirableModule
from solarr.files.records import ItemFile
from solarr.log_text import strip_urls
from solarr.media import ImportVerifyingModule, LibraryTarget, MediaItem

if TYPE_CHECKING:
    from solarr.library.missing_files import ScanOutcome

__all__ = ["REPAIR_AFTER", "IncompleteCheck", "repair_due", "replacement_checkable"]

logger = logging.getLogger(__name__)

#: How long files must have been missing before anything is downloaded for them.
REPAIR_AFTER = timedelta(days=1)


def repair_due(item_file: ItemFile, now: datetime) -> bool:
    """Whether some of the item's files have been missing for long enough."""

    since = item_file.incomplete_since
    return since is not None and now - since >= REPAIR_AFTER


def replacement_checkable(module: AcquirableModule, items: tuple[MediaItem, ...]) -> bool:
    """Whether an import could show a download to be the whole of ``items``.

    A module that verifies downloads holds one that would replace files when
    their length is neither on record nor measurable, and that of a missing
    file never is (ADR-0092). Such a download would only sit there.
    """

    return not isinstance(module, ImportVerifyingModule) or module.length_known(items)


@dataclass(frozen=True, slots=True)
class IncompleteCheck:
    """What the automatic passes ask before they search for an incomplete item."""

    scan: Callable[[LibraryTarget], ScanOutcome]
    module_for: Callable[[str], AcquirableModule | None]
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    #: Why each title was last left out: RSS sync asks every few minutes.
    _said: dict[LibraryTarget, str] = field(default_factory=dict["LibraryTarget", str])

    def due(self, item_file: ItemFile) -> bool:
        return repair_due(item_file, self.clock())

    def looked_at(self, target: LibraryTarget) -> bool:
        """Bring the title's records up to date with the disk; whether that could be done."""

        try:
            skipped = self.scan(target).skipped
        except Exception as error:  # noqa: BLE001 -- one title never ends the pass
            skipped = strip_urls(str(error))
        if skipped is not None:
            self._left_out(target, skipped)
        return skipped is None

    def checkable(self, item: MediaItem) -> bool:
        module = self.module_for(item.target.owner)
        if module is None:
            return False
        if replacement_checkable(module, (item,)):
            self._said.pop(item.target, None)
            return True
        self._left_out(item.target, "its runtime is unknown, so a replacement could not be checked")
        return False

    def _left_out(self, target: LibraryTarget, reason: str) -> None:
        if self._said.get(target) == reason:
            return
        self._said[target] = reason
        logger.info(
            "%s/%s is incomplete and not searched for: %s", target.owner, target.key, reason
        )
