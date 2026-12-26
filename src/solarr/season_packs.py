"""When a pack may be grabbed although it would not improve every item (ADR-0085).

Upstream's *Season Pack Upgrade* setting (Sonarr ``develop``,
``UpgradeDiskSpecification``): an item without a file counts as improved, and
the improved share of the pack is compared with the chosen rule.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from solarr.diagnostics import SettingValues

__all__ = [
    "PACK_THRESHOLD_RANGE",
    "PackUpgradeMode",
    "PackUpgradeRule",
    "SeasonPackSettings",
]

logger = logging.getLogger(__name__)

MODE_SETTING = "season_packs.upgrade"
THRESHOLD_SETTING = "season_packs.threshold"

#: Whole percent. Upstream also allows 0, which takes a pack that improves nothing.
PACK_THRESHOLD_RANGE = (1, 100)
DEFAULT_THRESHOLD = 100


class PackUpgradeMode(StrEnum):
    """How many of a pack's items it must add or improve."""

    ALL = "all"
    THRESHOLD = "threshold"
    ANY = "any"


@dataclass(frozen=True, slots=True)
class PackUpgradeRule:
    mode: PackUpgradeMode = PackUpgradeMode.ALL
    #: Percent of the pack's items, read only by ``THRESHOLD``.
    threshold: int = DEFAULT_THRESHOLD

    def admits(self, improved: int, total: int) -> bool:
        """Whether adding or improving ``improved`` of ``total`` items is enough.

        Never for none: such a download could only be thrown away.
        """

        if self.mode is PackUpgradeMode.ANY:
            return improved > 0
        required = 100 if self.mode is PackUpgradeMode.ALL else self.threshold
        return improved > 0 and improved * 100 >= required * total

    @property
    def requirement(self) -> str:
        """What the rule asks for, to end a refusal with."""

        if self.mode is PackUpgradeMode.ANY:
            return "at least one is required"
        if self.mode is PackUpgradeMode.ALL:
            return "all are required"
        return f"{self.threshold}% are required"


class SeasonPackSettings:
    """The saved rule; an unsaved or unreadable value is upstream's default."""

    def __init__(self, settings: SettingValues) -> None:
        self._settings = settings

    def current(self) -> PackUpgradeRule:
        try:
            mode = PackUpgradeMode(self._settings.get(MODE_SETTING) or PackUpgradeMode.ALL)
        except ValueError:
            mode = PackUpgradeMode.ALL
        try:
            threshold = int(self._settings.get(THRESHOLD_SETTING) or DEFAULT_THRESHOLD)
        except ValueError:
            threshold = DEFAULT_THRESHOLD
        low, high = PACK_THRESHOLD_RANGE
        return PackUpgradeRule(mode, threshold if low <= threshold <= high else DEFAULT_THRESHOLD)

    def update(self, rule: PackUpgradeRule) -> PackUpgradeRule:
        low, high = PACK_THRESHOLD_RANGE
        if not low <= rule.threshold <= high:
            raise ValueError(f"the season pack threshold must be between {low} and {high} percent")
        self._settings.set(MODE_SETTING, rule.mode.value)
        self._settings.set(THRESHOLD_SETTING, str(rule.threshold))
        logger.info("season packs: of the episodes added or improved, %s", rule.requirement)
        return rule
