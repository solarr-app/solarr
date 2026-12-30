"""Root folders and host-owned target facts (ADR-0026 Decision 1).

Identification and location are native concepts, not compatibility sidecars: a
native client asking where a series lives on disk deserves an answer for the
same reason an ecosystem tool does. Nothing here reads a media kind — a target
is an opaque owner and key throughout, so no core path branches on what kind of
thing it is describing.
"""

from __future__ import annotations

import logging
import os
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Literal

from sqlalchemy import Engine, select

from solarr.events import EventBus, TargetMonitoringChanged
from solarr.host import WriteCoordinator
from solarr.media import FutureScopedModule, LibraryTarget, NumberingWrite, PresentableModule
from solarr.policy.profiles import QualityProfileService
from solarr.queue import ImportUnfinishedError, UnfinishedImport
from solarr.storage.details import (
    ItemMonitoring,
    ItemMonitoringStore,
    TargetDetails,
    TargetDetailStore,
)
from solarr.storage.folders import RootFolder, RootFolderStore, normalize_root_path
from solarr.storage.schema import ItemFileRow
from solarr.transaction import commit_pending, store_session

logger = logging.getLogger(__name__)

__all__ = [
    "BulkEditOutcome",
    "BulkTargetEditService",
    "LibraryDetailService",
    "MonitoringPreset",
    "MonitoringPresetOutcome",
    "RootFolderService",
    "TargetMonitoringService",
]

MonitoringPreset = Literal["all", "missing", "future", "none"]


@dataclass(frozen=True, slots=True)
class MonitoringPresetOutcome:
    """The catalog and state committed by one target-wide monitoring action."""

    preset: MonitoringPreset
    target_monitored: bool
    item_count: int
    monitored_item_count: int
    missing_item_count: int


class TargetMonitoringService:
    """Apply one monitoring preset to a target's complete current catalog."""

    def __init__(
        self,
        engine: Engine,
        modules: Callable[[], Sequence[PresentableModule]],
        writes: WriteCoordinator,
        events: EventBus | None = None,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
    ) -> None:
        self._engine = engine
        self._modules = modules
        self._today = today
        self._writes = writes
        self._events = events
        self._details = TargetDetailStore(engine)
        self._monitoring = ItemMonitoringStore(engine)

    def apply(self, target: LibraryTarget, preset: MonitoringPreset) -> MonitoringPresetOutcome:
        """Resolve and commit the preset while no other in-process write can intervene.

        A :class:`ValueError` refuses ``future`` where the media type has none.
        """

        def run() -> MonitoringPresetOutcome:
            module = self._owning(target)
            item_keys = tuple(item.item.key for item in module.presentation(target).items)
            future: frozenset[str] = frozenset()
            if preset == "future":
                if not isinstance(module, FutureScopedModule):
                    raise ValueError(f"{target.owner} titles have no future items to monitor")
                future = module.future_items(target, self._today())
            with store_session(self._engine) as session, session.begin():
                present = set(
                    session.scalars(
                        select(ItemFileRow.item_key).where(
                            ItemFileRow.owner == target.owner,
                            ItemFileRow.target_key == target.key,
                        )
                    )
                )
                target_monitored = preset != "none"
                states = {
                    key: preset == "all"
                    or (preset == "missing" and key not in present)
                    or key in future
                    for key in item_keys
                }
                existing = self._details.get(target)
                self._details._record(
                    session,
                    TargetDetails(target, monitored=target_monitored)
                    if existing is None
                    else replace(existing, monitored=target_monitored),
                )
                for key, monitored in states.items():
                    self._monitoring._record(session, ItemMonitoring(target, key, monitored))
            return MonitoringPresetOutcome(
                preset,
                target_monitored,
                len(item_keys),
                sum(states.values()),
                sum(key not in present for key in item_keys),
            )

        outcome = self._writes.run(run)
        if self._events is not None:
            self._events.publish(TargetMonitoringChanged(target))
        return outcome

    def _owning(self, target: LibraryTarget) -> PresentableModule:
        for module in self._modules():
            if module.owner == target.owner:
                return module
        raise LookupError(f"no media module owns {target.owner} titles")


def _unusable_root(path: str) -> str | None:
    """Why titles cannot be filed in ``path``, or ``None`` when they can."""

    if "\x00" in path or not os.path.isabs(path):
        return f"{path} is not a full path; start it with /"
    try:
        # Written to rather than asked about: a network share's permissions are
        # the server's, and only a write finds them out. The file has no name.
        with tempfile.TemporaryFile(dir=path):
            return None
    except FileNotFoundError:
        return f"{path} does not exist on this host"
    except NotADirectoryError:
        return f"{path} is not a folder"
    except OSError as error:
        return f"Solarr cannot write in {path}: {error.strerror or error}"


class RootFolderService:
    """Transport-independent root folder lifecycle, written under the coordinator."""

    def __init__(self, store: RootFolderStore, writes: WriteCoordinator) -> None:
        self._store = store
        self._writes = writes

    def add(self, folder: RootFolder) -> RootFolder:
        """Record a folder this host can file titles in, or refuse with the reason.

        Checked here, where the person can still correct it, as upstream's
        ``RootFolderService.Add`` does: a path with a typo was accepted
        and failed days later, at the first import. A folder already
        recorded is not asked again; health reports one that goes away.
        """

        path = normalize_root_path(folder.path)
        # One already recorded is refused as that, whatever its disk says now.
        if (
            path
            and path not in {held.path for held in self._store.list()}
            and (refusal := _unusable_root(path)) is not None
        ):
            raise ValueError(refusal)
        return self.adopt(folder)

    def adopt(self, folder: RootFolder) -> RootFolder:
        """Record a folder another application already files in, as it is.

        A migration runs before its disks are necessarily mounted here.
        """

        return self._writes.run(lambda: self._store.add(folder))

    def rename(self, key: str, name: str | None) -> RootFolder:
        return self._writes.run(lambda: self._store.rename(key, name))

    def remove(self, key: str) -> str:
        return self._writes.run(lambda: self._store.remove(key))

    def get(self, key: str) -> RootFolder:
        return self._store.get(key)

    def list(self) -> tuple[RootFolder, ...]:
        return self._store.list()

    def covering(self, path: str) -> str | None:
        """The key (path) of the stored root folder a path sits under, if any."""

        return self._store.covering(path)


class LibraryDetailService:
    """Where targets live, and what the host monitors."""

    def __init__(
        self,
        details: TargetDetailStore,
        monitoring: ItemMonitoringStore,
        writes: WriteCoordinator,
        events: EventBus | None = None,
        importing: Callable[[LibraryTarget], UnfinishedImport | None] = lambda _target: None,
    ) -> None:
        self._importing = importing
        self._details = details
        self._monitoring = monitoring
        self._writes = writes
        self._events = events

    def record(self, details: TargetDetails, *, created: bool | None = None) -> TargetDetails:
        """Store one target's details, defaulting ``added`` on the host's rule.

        ``created`` is what the caller's write was, not what the transport is:
        when it is stated and the caller said nothing about ``added``, a create
        stamps now — when a target was added is a fact the host knows whether or
        not the client said so — and an update keeps what the target already
        had rather than restamping it. A target being updated that somehow has
        no stored row is stamped too, because the alternative is a record whose
        ``added`` stays unknown forever.

        Omitting ``created`` records ``added`` exactly as given. That is what
        the importers want: an upstream timestamp, or nothing when upstream
        carried none, and never a stamp of when the import happened.
        """

        if created is not None and details.added is None:
            existing = self._details.get(details.target)
            details = replace(
                details,
                added=datetime.now(UTC) if created or existing is None else existing.added,
            )

        def run() -> TargetDetails:
            # An unfinished import has names in the folder recorded now.
            if unfinished := self._importing(details.target):
                held = self._details.get(details.target)
                if held is not None and (held.path, held.root_folder) != (
                    details.path,
                    details.root_folder,
                ):
                    raise ImportUnfinishedError(
                        unfinished.refusal("move the title once that has finished")
                    )
            return self._details.record(details)

        return self._writes.run(run)

    def forget_target(self, target: LibraryTarget) -> None:
        """Drop everything the host knows about one target, items included."""

        def run() -> None:
            self._details.forget(target)
            self._monitoring.forget_target(target)

        self._writes.run(run)

    def get(self, target: LibraryTarget) -> TargetDetails | None:
        return self._details.get(target)

    def set_monitor_new_items(self, target: LibraryTarget, value: bool) -> None:
        """Whether a new group of items a refresh finds starts monitored (ADR-0056)."""

        self._writes.run(lambda: self._details.set_monitor_new_items(target, value))

    def monitor_item(self, target: LibraryTarget, item_key: str, *, monitored: bool) -> None:
        self._writes.run(
            lambda: self._monitoring.record(ItemMonitoring(target, item_key, monitored))
        )
        self._announce(target)

    def set_monitoring(
        self,
        target: LibraryTarget,
        *,
        monitored: bool | None = None,
        items: Mapping[str, bool] | None = None,
    ) -> None:
        """Set what the host monitors for one target, in one critical section.

        The target flag and its item flags are one editorial act — "stop
        watching this series except the finale" is a single decision — so they
        are written together rather than as a burst of requests a reader could
        see half of. ``None`` and an empty mapping both mean "say nothing about
        this", which is what makes repeating the same request a no-op.

        A target flag is recorded even when nothing else about the target is,
        because monitoring is a host-owned fact keyed on the opaque target
        rather than a column of whatever aggregate the media module stores.
        """

        states = dict(items or {})
        if monitored is None and not states:
            return

        def run() -> None:
            if monitored is not None:
                existing = self._details.get(target)
                self._details.record(
                    TargetDetails(target, monitored=monitored)
                    if existing is None
                    else replace(existing, monitored=monitored)
                )
            for item_key, value in states.items():
                self._monitoring.record(ItemMonitoring(target, item_key, value))

        self._writes.run(run)
        self._announce(target)

    def _announce(self, target: LibraryTarget) -> None:
        """Announced after the write, so a reader never refetches the old state."""

        if self._events is not None:
            self._events.publish(TargetMonitoringChanged(target))

    def item_monitored(self, target: LibraryTarget, item_key: str) -> bool | None:
        return self._monitoring.get(target, item_key)

    def monitored_items(self, target: LibraryTarget) -> dict[str, bool]:
        """One target's recorded item flags, keyed by item; unrecorded items are absent."""

        return {state.item_key: state.monitored for state in self._monitoring.list(target)}

    def all_details(self, owner: str | None = None) -> Mapping[LibraryTarget, TargetDetails]:
        """Every stored target's details, or one owner's, keyed by target, in one read."""

        return self._details.by_target(owner)

    def all_monitored_items(
        self, owner: str | None = None
    ) -> Mapping[LibraryTarget, Mapping[str, bool]]:
        """Every recorded item flag, grouped by target, in one read.

        The per-target readers above are what a detail page wants; a list over
        the whole library wants this, because the alternative is a query per
        row and the library is as large as the person's collection.
        """

        return self._monitoring.flags(owner)


@dataclass(frozen=True, slots=True)
class BulkEditOutcome:
    """What one target in a bulk edit ended up doing."""

    target: LibraryTarget
    applied: bool
    error: str | None = None


class BulkTargetEditService:
    """One editorial decision applied to many targets at once.

    The reason this is a host operation rather than a loop in a client: a user
    selecting forty series and switching them to a profile means one decision,
    and a client applying it as forty requests can be interrupted halfway with
    no record of which half. Here the whole selection runs inside a single
    critical section of the write coordinator, so no other writer interleaves
    with it and no reader sees a partially applied batch commit alongside
    somebody else's edit.

    It is not one transaction: a target the host does not own cannot be edited,
    and refusing the other thirty-nine because one link was stale would be a
    worse answer than applying them and saying which one failed. Every target
    is reported, applied or not, and the caller decides what to do about it.
    """

    def __init__(
        self,
        details: LibraryDetailService,
        profiles: QualityProfileService,
        owned: Callable[[LibraryTarget], bool],
        writes: WriteCoordinator,
        numbering_writes: Mapping[str, NumberingWrite] | None = None,
    ) -> None:
        self._details = details
        self._profiles = profiles
        self._owned = owned
        self._writes = writes
        self._numbering_writes = numbering_writes or {}

    def apply(
        self,
        targets: Sequence[LibraryTarget],
        *,
        monitored: bool | None = None,
        profile: str | None = None,
        unassign_profile: bool = False,
        numbering: str | None = None,
    ) -> tuple[BulkEditOutcome, ...]:
        """Apply one monitoring value, profile assignment, numbering, or several of them.

        ``None`` says nothing, exactly as it does for a single target: omitting
        ``monitored`` leaves monitoring alone, and omitting all is refused
        rather than answered with a list of targets nothing happened to.
        Clearing an assignment is ``unassign_profile``, because "use the
        default again" is a different act from "leave the assignment alone".
        """

        if not targets:
            raise ValueError("bulk edit needs at least one target")
        if monitored is None and profile is None and not unassign_profile and numbering is None:
            raise ValueError("bulk edit states no change")
        if profile is not None and unassign_profile:
            raise ValueError("bulk edit cannot both assign and unassign a profile")
        if len(set(targets)) != len(targets):
            raise ValueError("bulk edit names a target twice")

        def run() -> tuple[BulkEditOutcome, ...]:
            if profile is not None:
                try:
                    stored_profile = self._profiles.get(profile)
                except LookupError:
                    stored_profile = None
                if stored_profile is not None:
                    checked_owners: set[str] = set()
                    for target in targets:
                        if target.owner in checked_owners:
                            continue
                        try:
                            self._profiles.validate_domain(target, stored_profile)
                        except LookupError:
                            checked_owners.add(target.owner)
                            continue
                        except ValueError:
                            if self._owned(target):
                                raise
                            continue
                        checked_owners.add(target.owner)
            outcomes: list[BulkEditOutcome] = []
            for target in targets:
                outcomes.append(self._one(target, monitored, profile, unassign_profile, numbering))
                # Each target commits on its own: one reported as applied
                # stays applied whatever a later target does (ADR-0076).
                commit_pending()
            return tuple(outcomes)

        return self._writes.run(run)

    def _one(
        self,
        target: LibraryTarget,
        monitored: bool | None,
        profile: str | None,
        unassign_profile: bool,
        numbering: str | None,
    ) -> BulkEditOutcome:
        if not self._owned(target):
            return BulkEditOutcome(target, False, f"no media module owns {target.owner} titles")
        try:
            # What can refuse comes before the first write that stays: the
            # numbering is checked, then the profile assigned, then both stand.
            write = self._numbering_writes.get(target.owner)
            if numbering is not None:
                if write is None:
                    raise ValueError("this title has no choice of numbering")
                write.check(numbering)
            if profile is not None:
                self._profiles.assign(target, profile)
            elif unassign_profile:
                self._profiles.unassign(target)
            if numbering is not None and write is not None:
                write(target, numbering)
            if monitored is not None:
                self._details.set_monitoring(target, monitored=monitored)
        except (LookupError, ValueError) as error:
            return BulkEditOutcome(target, False, str(error))
        return BulkEditOutcome(target, True)
