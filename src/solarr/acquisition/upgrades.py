"""Item file state and the upgrade loop (ADR-0022 Decision 5).

The loop asks one question per item — is what is present good enough under the
target's profile — and it asks it media-kind-blind: modules hand core their
targets, core expands each into opaque item keys, and the profile's cutoff
decides. Nothing here reads an episode number or an edition.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from solarr.acquisition.repairs import IncompleteCheck
from solarr.acquisition.service import AcquisitionService
from solarr.events import EventBus, ItemFileChanged
from solarr.files.records import ItemFile
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget, MediaTypeModule, WantedExclusions, WantedScopedModule
from solarr.policy.profiles import QualityProfileService
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.files import ItemFileStore

if TYPE_CHECKING:
    from solarr.library.service import LibraryDetailService

__all__ = ["ItemFileService", "UpgradeCandidate", "UpgradeService"]


class ItemFileService:
    """Transport-independent item file state, written under the coordinator."""

    def __init__(
        self, store: ItemFileStore, writes: WriteCoordinator, events: EventBus | None = None
    ) -> None:
        self._store = store
        self._writes = writes
        self._events = events

    def record(self, item_file: ItemFile) -> ItemFile:
        stored = self._writes.run(lambda: self._store.record(item_file))
        self._announce(stored.target, stored.item_key)
        return stored

    def mark_parts_missing(
        self,
        target: LibraryTarget,
        item_key: str,
        missing_paths: Collection[str],
        *,
        lost: bool = True,
    ) -> bool:
        """Set which parts of one item's file are missing; whether that changed.

        ``lost`` is false for parts deleted on request.
        """

        changed = self._writes.run(
            lambda: self._store.mark_parts_missing(target, item_key, missing_paths, lost=lost)
        )
        if changed:
            self._announce(target, item_key)
        return changed

    def forget(self, target: LibraryTarget, item_key: str) -> None:
        self._writes.run(lambda: self._store.forget(target, item_key))
        self._announce(target, item_key)

    def _announce(self, target: LibraryTarget, item_key: str) -> None:
        if self._events is not None:
            self._events.publish(ItemFileChanged(target, item_key))

    def forget_target(self, target: LibraryTarget) -> None:
        self._writes.run(lambda: self._store.forget_target(target))

    def get(self, target: LibraryTarget, item_key: str) -> ItemFile | None:
        return self._store.get(target, item_key)

    def list(
        self, target: LibraryTarget | None = None, *, owner: str | None = None
    ) -> tuple[ItemFile, ...]:
        return self._store.list(target, owner=owner)

    def at_path(self, path: str) -> tuple[ItemFile, ...]:
        return self._store.at_path(path)

    def present(self, owner: str | None = None) -> Mapping[LibraryTarget, Mapping[str, ItemFile]]:
        return self._store.present(owner)


@dataclass(frozen=True, slots=True)
class UpgradeCandidate:
    """One item whose present file does not satisfy its profile's cutoff."""

    target: LibraryTarget
    item_key: str
    profile: str
    present: ItemFile | None
    reason: str
    #: Whether a grab may replace what is present: always for a missing item,
    #: otherwise only under a profile that allows upgrades.
    upgradable: bool = True
    #: Only a proper or repack of the present file's quality may replace it,
    #: which RSS sync checks before judging.
    revision_only: bool = False


class UpgradeService:
    def __init__(
        self,
        modules: Callable[[], Sequence[MediaTypeModule]],
        files: ItemFileService,
        profiles: QualityProfileService,
        acquisitions: AcquisitionService,
        details: LibraryDetailService,
        target_modules: Callable[[LibraryTarget], Sequence[MediaTypeModule]] | None = None,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
        acquisition_enabled: Callable[[str], bool] = lambda _owner: True,
        require_enabled: Callable[[str], None] = lambda _owner: None,
        incomplete: IncompleteCheck | None = None,
    ) -> None:
        self._incomplete = incomplete
        self._modules = modules
        self._today = today
        self._acquisition_enabled = acquisition_enabled
        self._require_enabled = require_enabled
        # A one-target question loads only that target's record; without it
        # the whole library is loaded and searched.
        self._target_modules: Callable[[LibraryTarget], Sequence[MediaTypeModule]] = (
            target_modules or (lambda _target: self._modules())
        )
        self._files = files
        self._profiles = profiles
        self._acquisitions = acquisitions
        self._details = details

    def cutoff_unmet(
        self,
        target: LibraryTarget | None = None,
        *,
        formats: bool = False,
        listed: bool = True,
        revisions: bool = False,
    ) -> tuple[UpgradeCandidate, ...]:
        """Every item that still wants a better file, in module order.

        An item with no file at all is unmet rather than skipped: "nothing is
        present" and "something too poor is present" are the same answer to the
        only question the loop asks. A present file is unmet as upstream's
        Wanted → Cutoff Unmet decides (``DecisionPolicy.cutoff_shortfall``):
        quality alone, and nothing under a profile that allows no upgrades
        unless its quality ranks below every allowed one. ``formats``
        adds upstream's custom-format cutoff, which automatic grabs honor.

        ``listed`` leaves out what the module's upstream Wanted lists leave out
        (``WantedScopedModule``; for series: unaired missing episodes and specials
        below the cutoff); a target's own detail page and RSS sync ask
        without it. ``revisions`` adds every other present file, since a proper
        or repack of its quality may replace it whatever the profile says
        (``UpgradableSpecification.IsRevisionUpgrade``): RSS sync's question.
        """

        # Files, assignments, profiles and formats are read once for the whole
        # sweep: the library is as large as the person's collection, and a
        # read per target or per item made the wanted list unanswerable on a
        # real one.
        present_files = {
            (item_file.target, item_file.item_key): item_file
            for item_file in self._files.list(target)
        }
        owned_targets = tuple(
            (module, owned)
            for module in (self._modules() if target is None else self._target_modules(target))
            for owned in module.targets()
            if target is None or owned == target
        )
        policies = self._profiles.policies(tuple(owned for _, owned in owned_targets))
        today = self._today()
        candidates: list[UpgradeCandidate] = []
        for module, owned in owned_targets:
            policy = policies[owned]
            excluded = (
                module.wanted_exclusions(owned, today)
                if listed and isinstance(module, WantedScopedModule)
                else WantedExclusions()
            )
            for item in module.expand(owned):
                present = present_files.get((owned, item.key))
                if present is None:
                    if item.key not in excluded.unreleased:
                        candidates.append(
                            UpgradeCandidate(
                                owned, item.key, policy.profile.key, None, "no file is present"
                            )
                        )
                    continue
                if item.key in excluded.no_cutoff:
                    continue
                shortfall = policy.cutoff_shortfall(present, formats=formats)
                if revisions and (shortfall is None or not policy.profile.upgrade_allowed):
                    candidates.append(
                        UpgradeCandidate(
                            owned,
                            item.key,
                            policy.profile.key,
                            present,
                            "only a proper or repack may replace the present file",
                            revision_only=True,
                        )
                    )
                elif shortfall is not None:
                    candidates.append(
                        UpgradeCandidate(
                            owned,
                            item.key,
                            policy.profile.key,
                            present,
                            shortfall,
                            policy.profile.upgrade_allowed,
                        )
                    )
        return tuple(candidates)

    def monitored_cutoff_unmet(
        self, target: LibraryTarget | None = None
    ) -> tuple[UpgradeCandidate, ...]:
        """Unmet items eligible for the monitored upgrade sweep."""

        return self._monitored(self.cutoff_unmet(target))

    def monitored_upgradable(self) -> tuple[UpgradeCandidate, ...]:
        """Monitored items an automatic grab may still improve (RSS sync).

        The monitored cutoff-unmet items plus, under a profile that allows
        upgrades, those whose file is below its cutoff format score: upstream's
        RSS sync grabs a format upgrade its Wanted list does not show. Every
        other monitored present file is a candidate for a proper or repack of
        its quality only, which the decision gate enforces. Unaired
        episodes and specials are included, as are incomplete items due a
        repair: upstream's RSS sync judges a
        release for any monitored item, whatever its Wanted lists show.
        """

        return self._with_repairs(
            lambda: self._monitored(self.cutoff_unmet(formats=True, listed=False, revisions=True)),
        )

    def searchable(self, target: LibraryTarget | None = None) -> tuple[UpgradeCandidate, ...]:
        """What an automatic search looks for: the monitored unmet items, and
        the incomplete ones due a repair, which no Wanted list shows."""

        return self._with_repairs(lambda: self.monitored_cutoff_unmet(target), target)

    def _with_repairs(
        self,
        unmet: Callable[[], tuple[UpgradeCandidate, ...]],
        target: LibraryTarget | None = None,
    ) -> tuple[UpgradeCandidate, ...]:
        """The unmet items and the repairs, each item once.

        The repairs come first: their scan can forget a record or stop its
        monitoring, which the unmet items must be read after.
        """

        repairs, unseen = self._repairs(target)
        if not repairs and not unseen:
            return unmet()
        # A repair outranks what else its present file allows.
        settled = {(candidate.target, candidate.item_key) for candidate in repairs}
        return (
            *(
                candidate
                for candidate in unmet()
                if candidate.target not in unseen
                and (candidate.target, candidate.item_key) not in settled
            ),
            *repairs,
        )

    def _repairs(
        self, target: LibraryTarget | None
    ) -> tuple[tuple[UpgradeCandidate, ...], frozenset[LibraryTarget]]:
        """Monitored items to fetch again whole, because files of theirs have
        been gone for a while (ADR-0091), and the titles that could not be
        looked at, for which nothing is searched at all.

        The disk is asked again on every pass, due or not, so a part that came
        back in between starts its wait anew.
        """

        check = self._incomplete
        incomplete = (
            [
                item_file
                for item_file in self._files.list(target)
                if item_file.incomplete and self._acquisition_enabled(item_file.target.owner)
            ]
            if check is not None
            else []
        )
        if check is None or not incomplete:
            return (), frozenset()
        seen = {
            owned: check.looked_at(owned)
            for owned in dict.fromkeys(item_file.target for item_file in incomplete)
        }
        # After the scans, which may stop the monitoring of what is all gone.
        monitored = self._monitoring()
        repairs: list[UpgradeCandidate] = []
        for item_file in incomplete:
            owned = item_file.target
            if not seen[owned] or not monitored(owned, item_file.item_key):
                continue
            current = self._files.get(owned, item_file.item_key)
            if current is None or not check.due(current):
                continue
            items = {
                item.key: item
                for module in self._target_modules(owned)
                if module.owner == owned.owner
                for item in module.expand(owned)
            }
            item = items.get(current.item_key)
            if item is None or not check.checkable(item):
                continue
            gone = sum(part.missing for part in current.primary_parts)
            repairs.append(
                UpgradeCandidate(
                    owned,
                    current.item_key,
                    self._profiles.effective(owned).key,
                    current,
                    f"{gone} of {len(current.primary_parts)} files are missing",
                )
            )
        return tuple(repairs), frozenset(owned for owned, looked in seen.items() if not looked)

    def _monitored(self, candidates: tuple[UpgradeCandidate, ...]) -> tuple[UpgradeCandidate, ...]:
        monitored = self._monitoring()
        return tuple(
            candidate for candidate in candidates if monitored(candidate.target, candidate.item_key)
        )

    def _monitoring(self) -> Callable[[LibraryTarget, str], bool]:
        """Whether an item is monitored, from one read of the library's flags."""

        details = self._details.all_details()
        flags = self._details.all_monitored_items()

        def monitored(target: LibraryTarget, item_key: str) -> bool:
            stored = details.get(target)
            return (stored is None or stored.monitored) and (
                flags.get(target, {}).get(item_key) is not False
            )

        return monitored

    def run(
        self, target: LibraryTarget | None = None, category: str = ""
    ) -> tuple[AcquisitionRecord, ...]:
        """Start one acquisition per monitored, unmet item.

        One item per acquisition, deliberately: a pack that covers several
        items is the search's business, and grouping here would decide it
        before any indexer had been asked. An item a grab of this run already
        covered — a multi-episode release, a pack — is not searched again.
        """

        if target is not None:
            self._require_enabled(target.owner)
        records: list[AcquisitionRecord] = []
        live: set[tuple[LibraryTarget, str]] = set()
        for candidate in self.searchable(target):
            if not self._acquisition_enabled(candidate.target.owner):
                continue
            if (candidate.target, candidate.item_key) in live:
                continue
            record = self._acquisitions.start(candidate.target, (candidate.item_key,), category)
            if record.state is AcquisitionState.GRABBED:
                live.update((record.target, item_key) for item_key in record.item_keys)
            records.append(record)
        return tuple(records)
