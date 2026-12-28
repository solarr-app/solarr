"""Noticing library files deleted outside Solarr (ADR-0078, ADR-0091).

After a title's catalog refresh, as upstream rescans after ``RefreshSeries``
and ``RefreshMovie``, each recorded file of the title is looked for on disk;
every part of each record. A record whose primary parts are all gone is
forgotten, so the item reads as missing, and with *unmonitor deleted items* on
its item stops being monitored, so it is not acquired again. Otherwise each
part's ``missing`` flag is set or cleared, and the record stays. A root folder
that is missing or empty is taken for an unmounted drive and the title is not
looked at, as upstream skips the scan.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from solarr.diagnostics import SettingValues
from solarr.files import ItemFile
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget, LostFileModule, MonitoringChange
from solarr.storage import RootFolder, TargetDetails

__all__ = [
    "UNMONITOR_DELETED_SETTING",
    "MissingFileScan",
    "ScanOutcome",
    "UnmonitorDeletedSettings",
]

logger = logging.getLogger(__name__)

UNMONITOR_DELETED_SETTING = "media.unmonitor_deleted"


class UnmonitorDeletedSettings:
    """The saved setting; unsaved or unreadable is off, as upstream's default."""

    def __init__(self, settings: SettingValues) -> None:
        self._settings = settings

    def enabled(self) -> bool:
        return self._settings.get(UNMONITOR_DELETED_SETTING) == "true"

    def set_enabled(self, enabled: bool) -> bool:
        self._settings.set(UNMONITOR_DELETED_SETTING, "true" if enabled else "false")
        logger.info("unmonitoring items whose file is deleted %s", "on" if enabled else "off")
        return enabled


class ItemFiles(Protocol):
    def list(self, target: LibraryTarget | None = None) -> Sequence[ItemFile]: ...

    def get(self, target: LibraryTarget, item_key: str) -> ItemFile | None: ...

    def forget(self, target: LibraryTarget, item_key: str) -> None: ...

    def mark_parts_missing(
        self, target: LibraryTarget, item_key: str, missing_paths: Collection[str]
    ) -> bool: ...


class Details(Protocol):
    def get(self, target: LibraryTarget) -> TargetDetails | None: ...

    def set_monitoring(
        self,
        target: LibraryTarget,
        *,
        monitored: bool | None = None,
        items: Mapping[str, bool] | None = None,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class ScanOutcome:
    """Which items' records were forgotten, or why the title was not looked at."""

    forgotten: tuple[str, ...] = ()
    skipped: str | None = None


class MissingFileScan:
    def __init__(
        self,
        files: ItemFiles,
        details: Details,
        root_folder: Callable[[str], RootFolder],
        organizing: Callable[[], Iterable[LibraryTarget]],
        removing: Callable[[], Iterable[LibraryTarget]],
        module_for: Callable[[LibraryTarget], object | None],
        settings: UnmonitorDeletedSettings,
        writes: WriteCoordinator,
        importing: Callable[[], Iterable[LibraryTarget]] = lambda: (),
    ) -> None:
        self._files = files
        self._details = details
        self._root_folder = root_folder
        self._organizing = organizing
        self._removing = removing
        self._module_for = module_for
        self._settings = settings
        self._writes = writes
        self._importing = importing

    def scan(self, target: LibraryTarget) -> ScanOutcome:
        recorded = tuple(self._files.list(target))
        # Nothing else is read for a title whose files are as recorded, which is
        # nearly every title on nearly every pass.
        if not any(map(_outdated, recorded)):
            return ScanOutcome()
        details = self._details.get(target)
        if details is None or details.root_folder is None:
            return ScanOutcome(skipped="it has no root folder")
        try:
            root = Path(self._root_folder(details.root_folder).path)
        except LookupError:
            return ScanOutcome(skipped="its root folder is not configured")
        unavailable = _unavailable(root)
        if unavailable is not None:
            return ScanOutcome(skipped=unavailable)
        busy = self._busy(target)
        if busy is not None:
            return ScanOutcome(skipped=busy)
        # Resolved before the host write: a module may load the target's record.
        module = self._module_for(target) if self._settings.enabled() else None
        return self._writes.run(lambda: self._forget(target, recorded, root, module))

    def _busy(self, target: LibraryTarget) -> str | None:
        """Why this title's records may name files that are not there just now."""

        # A rename in flight moves files before it repaths their records.
        if target in set(self._organizing()):
            return "its files are being organized"
        # A removal deletes files before it forgets their records (ADR-0088).
        if target in set(self._removing()):
            return "its files are being removed"
        # An unfinished publication has only some of its parts in place (ADR-0091).
        if target in set(self._importing()):
            return "an import of it is unfinished"
        return None

    def _forget(
        self,
        target: LibraryTarget,
        recorded: tuple[ItemFile, ...],
        root: Path,
        module: object | None,
    ) -> ScanOutcome:
        """Under the host write, so an import or rename meanwhile is not undone."""

        # The wait for the write can be long (an import copies under it): a
        # drive unmounted meanwhile must not read as every file deleted.
        unavailable = _unavailable(root)
        if unavailable is not None:
            return ScanOutcome(skipped=unavailable)
        # Either may have started while waiting for the write lock.
        busy = self._busy(target)
        if busy is not None:
            return ScanOutcome(skipped=busy)
        forgotten: list[str] = []
        for item_file in recorded:
            current = self._files.get(target, item_file.item_key)
            # Looked for again: an import or upgrade meanwhile recorded a
            # file that is there.
            if current is None:
                continue
            # One look per part, for both decisions.
            gone = {part.path: _gone(part.path, root) for part in current.all_parts}
            if all(gone[part.path] for part in current.primary_parts):
                self._files.forget(target, item_file.item_key)
                forgotten.append(item_file.item_key)
                logger.info(
                    "file %s of %s/%s is no longer on disk; its record was removed",
                    current.path,
                    target.owner,
                    target.key,
                )
                continue
            flagged = {part.path for part in current.all_parts if part.missing}
            # A part the disk says nothing sure about keeps its flag.
            missing = {path for path, state in gone.items() if state} | {
                path for path in flagged if gone[path] is None
            }
            if missing != flagged:
                self._files.mark_parts_missing(target, item_file.item_key, missing)
                logger.info(
                    "%d of %d parts of %s of %s/%s are now flagged missing",
                    len(missing),
                    len(current.all_parts),
                    current.path,
                    target.owner,
                    target.key,
                )
        if forgotten and self._settings.enabled():
            change = _monitoring(module, target, frozenset(forgotten))
            self._details.set_monitoring(target, monitored=change.target, items=change.items)
        return ScanOutcome(tuple(forgotten))


def _monitoring(
    module: object | None, target: LibraryTarget, keys: frozenset[str]
) -> MonitoringChange:
    if isinstance(module, LostFileModule):
        return module.lost_file_monitoring(target, keys)
    return MonitoringChange(None, {key: False for key in sorted(keys)})


def _unavailable(root: Path) -> str | None:
    """Why a root folder looks unmounted, as upstream's scan checks it."""

    try:
        with os.scandir(root) as entries:
            if next(entries, None) is None:
                return f"its root folder {root} is empty"
    except (FileNotFoundError, NotADirectoryError):
        return f"its root folder {root} does not exist"
    except OSError as error:
        return f"its root folder {root} cannot be read: {error.strerror or error}"
    return None


def _absent(path: str) -> bool | None:
    """Whether the disk says nothing is there; None when it will not say."""

    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return None
    return False


def _outdated(item_file: ItemFile) -> bool:
    """Whether the disk may no longer match what the record says is missing."""

    primaries_absent = True
    for part in item_file.all_parts:
        absent = _absent(part.path)
        if absent is not None and absent != part.missing:
            return True
        if part.role == "primary" and not absent:
            primaries_absent = False
    # A record kept by a failed removal can already flag every primary part.
    return primaries_absent


def _gone(path: str, root: Path) -> bool | None:
    """Whether the file is deleted; None when the disk says nothing sure.

    That is absent on a drive known to be there. The root folder's check covers
    what lies below it. A file whose real location is elsewhere (a symlinked
    title folder, a path set outside the root) counts as deleted only while its
    own folder exists: an unmounted share takes that folder with it.
    """

    absent = _absent(path)
    if not absent:
        return absent
    real = Path(os.path.realpath(path))
    if real.is_relative_to(Path(os.path.realpath(root))) or real.parent.is_dir():
        return True
    return None
