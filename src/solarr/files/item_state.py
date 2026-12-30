"""Facts about a title's items that more than one part of the host decides by.

Whether an item is out, has a whole file, or is being downloaded: stated once,
so that a search, a list and a request cannot disagree about it.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from solarr.files.records import ItemFile
from solarr.media import LibraryTarget, WantedScopedModule
from solarr.queue import AcquisitionRecord

__all__ = ["live_items", "unreleased_items", "whole_files"]


def unreleased_items(module: object, target: LibraryTarget, today: date) -> frozenset[str]:
    """The items not out yet, as the Wanted lists leave them out.

    Asked of the same module answer Wanted uses, so a title never counts as
    missing what Wanted does not list, or the other way round. A module that
    states none leaves it to the availability gate.
    """

    if not isinstance(module, WantedScopedModule):
        return frozenset()
    return module.wanted_exclusions(target, today).unreleased


def whole_files(files: Iterable[ItemFile]) -> frozenset[str]:
    """The items with a file of which nothing is missing."""

    return frozenset(item.item_key for item in files if not item.incomplete)


def live_items(records: Iterable[AcquisitionRecord]) -> set[tuple[LibraryTarget, str]]:
    """The items these live acquisitions may still import."""

    return {(record.target, item_key) for record in records for item_key in record.item_keys}
