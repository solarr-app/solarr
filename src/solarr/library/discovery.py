"""Unified metadata discovery and metadata-backed library adds (PLAN §5, 3.3).

One search box and one add, for every media type the host knows. A caller
states a term and gets candidates from every kind that has a configured
provider; it states a chosen identifier and gets a committed target. Neither
operation reads a media kind: the kinds are a registry supplied at the
composition root, and each one carries the owner its targets live under and the
write that commits them. Adding a third media type is a new registry entry, not
a branch here.

The add is retry-safe on purpose. A target's key is derived from the external
identifiers it was resolved by (``library_writes``), so re-adding the same
identifier addresses the same target — the second attempt reports the existing
target instead of failing, which is what lets a browser retry a request whose
response it never saw.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import PurePosixPath
from typing import Protocol

from solarr.library.service import RootFolderService
from solarr.library.writes import target_key_from_external_ids
from solarr.media import AudiobookRecord, LibraryTarget, MovieRecord, TvRecord
from solarr.plugins.metadata import AnswerCache, MetadataProviderService, NoMetadataSource
from solarr.plugins.registry import ActivationError
from solarr_plugin_api import (
    MetadataCandidate,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataQuery,
    MetadataResult,
)

__all__ = [
    "AddedTarget",
    "DiscoveryService",
    "FolderTaken",
    "HeldTargets",
    "KindBinding",
    "MetadataAdd",
    "ResolvedTitle",
    "SearchAnswer",
    "normalized_name",
    "once_per_title",
]

#: The largest number of candidates one search answers with. Discovery exists to
#: be chosen from, so "everything the provider matched" is exactly the answer
#: this surface refuses.
MAX_SEARCH_RESULTS = 50

DEFAULT_SEARCH_RESULTS = 20


class MetadataAdd(Protocol):
    """The write that commits one resolved metadata document as a target."""

    def __call__(
        self,
        result: MetadataResult,
        *,
        owner: str,
        provider_instance_key: str,
        refreshed: datetime,
        root_folder_key: str,
        profile_key: str,
        path: str,
        monitored: bool = ...,
        item_monitoring: bool | Mapping[str, bool] = ...,
    ) -> MovieRecord | TvRecord | AudiobookRecord: ...


class HeldTargets(Protocol):
    """The title one owner already has under each external id."""

    def __call__(
        self, owner: str, identifiers: Collection[MetadataIdentifier]
    ) -> Mapping[MetadataIdentifier, LibraryTarget]: ...


@dataclass(frozen=True, slots=True)
class KindBinding:
    """What core needs to know about one media kind to search and add it."""

    owner: str
    add: MetadataAdd
    #: The folder a new target of this kind is filed under, from its metadata.
    #: The owning media module's naming decides it (ADR-0050); absent, the
    #: pre-configuration ``Title (Year)`` default applies.
    folder: Callable[[MetadataResult], str] | None = None
    #: The writes committing a new target with each availability stage its
    #: module offers (ADR-0060), keyed by stage; absent for a kind that holds
    #: nothing back.
    availability_adds: Mapping[str, MetadataAdd] | None = None
    #: The choices of which items to monitor its module offers for a new target, keyed by word: each
    #: new item's flag, by item key. Absent for a
    #: kind whose target is watched as a whole.
    monitoring_choices: (
        Mapping[str, Callable[[MetadataResult, date], Mapping[str, bool]]] | None
    ) = None
    #: Alternate folders, tried in turn, when the default destination is already
    #: held by another target; keeps collision disambiguation inside the owning
    #: media module.
    disambiguated_folders: Callable[[MetadataResult], Sequence[str]] | None = None
    #: ``add`` with whatever it would ask the network for already fetched, so
    #: that it can run inside a write; absent where ``add`` asks for nothing.
    #: An availability choice replaces the prepared add with its own.
    prepare: Callable[[MetadataResult], MetadataAdd] | None = None
    #: ``prepare`` for each way its module can number a new target (ADR-0098),
    #: keyed by word; absent for a kind with no such choice.
    numbering_prepares: Mapping[str, Callable[[MetadataResult], MetadataAdd]] | None = None
    #: ``add`` without blocking on auxiliary network enrichment (e.g. TheXEM),
    #: for callers like requests that need an immediate commit.
    quick_add: MetadataAdd | None = None
    #: Background enrichment to run after a new target is created via ``quick_add``.
    after_quick_add: Callable[[LibraryTarget], object] | None = None


@dataclass(frozen=True, slots=True)
class SearchAnswer:
    """Candidates, plus the kinds this host could not search and why.

    An unsearchable kind is stated rather than silently dropped: "no series
    provider is configured" is a configuration answer a reader can act on, and
    an empty result list looks like "nothing matched" instead.
    """

    term: str
    candidates: tuple[MetadataCandidate, ...]
    unavailable: Mapping[str, str]
    #: The candidates already in the library, and the title each one is.
    held: Mapping[MetadataCandidate, LibraryTarget]
    #: The unavailable kinds this host has no source for at all, rather than one that failed.
    without_source: frozenset[str] = frozenset()
    #: The kinds that answered, so no candidates means nothing matched there.
    searched: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AddedTarget:
    """The target an add addressed, and whether this call is what created it."""

    target: LibraryTarget
    kind: str
    created: bool


@dataclass(frozen=True, slots=True)
class ResolvedTitle:
    """A title looked up and ready to be placed without asking the network again."""

    kind: str
    owner: str
    provider_key: str
    metadata: MetadataResult
    #: Everything it needs from the network is already bound.
    add: MetadataAdd
    #: Optional enrichment to run in the background when this title is newly created.
    after_add: Callable[[LibraryTarget], object] | None = None


class FolderTaken(ValueError):
    """Every folder a new title could be filed under belongs to another one."""


class DiscoveryService:
    def __init__(
        self,
        providers: MetadataProviderService,
        root_folders: RootFolderService,
        kinds: Mapping[MetadataKind, KindBinding],
        held: HeldTargets,
        *,
        path_in_use: Callable[[str], bool] | None = None,
        enabled: Callable[[str], bool] = lambda _owner: True,
        require_enabled: Callable[[str], None] = lambda _owner: None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if not kinds:
            raise ValueError("discovery requires at least one media kind binding")
        self._providers = providers
        self._root_folders = root_folders
        self._kinds = dict(kinds)
        self._held = held
        self._path_in_use = path_in_use
        self._enabled = enabled
        self._require_enabled = require_enabled
        self._now = now

    @property
    def kinds(self) -> tuple[str, ...]:
        """Every kind this host can search and add now, in registration order."""

        return tuple(kind.value for kind in self._on())

    def _on(self) -> tuple[MetadataKind, ...]:
        return tuple(kind for kind, binding in self._kinds.items() if self._enabled(binding.owner))

    def search(
        self,
        term: str,
        *,
        kinds: Sequence[str] = (),
        limit: int = DEFAULT_SEARCH_RESULTS,
    ) -> SearchAnswer:
        """Search every requested kind and interleave the answers fairly.

        Interleaved rather than concatenated: a term matching both a film and a
        series should not bury one behind twenty of the other, and the reader's
        first screen is what decides whether the search worked.
        """

        cleaned = term.strip()
        if not cleaned:
            raise ValueError("search term must be non-blank")
        bounded = max(1, min(limit, MAX_SEARCH_RESULTS))
        requested = self._requested(kinds)
        per_kind: list[tuple[MetadataCandidate, ...]] = []
        unavailable: dict[str, str] = {}
        without_source: set[str] = set()
        for kind in requested:
            try:
                per_kind.append(
                    self._providers.discover(MetadataQuery(kind, cleaned, limit=bounded))
                )
            except (ActivationError, LookupError, ValueError) as error:
                unavailable[kind.value] = str(error)
                if isinstance(error, NoMetadataSource):
                    without_source.add(kind.value)
        held = self.held_candidates([hit for answer in per_kind for hit in answer])
        candidates = _interleaved([once_per_title(answer, held) for answer in per_kind], bounded)
        return SearchAnswer(
            cleaned,
            candidates,
            unavailable,
            {hit: held[hit] for hit in candidates if hit in held},
            frozenset(without_source),
            tuple(sorted(kind.value for kind in requested if kind.value not in unavailable)),
        )

    def held_candidates(
        self, candidates: Sequence[MetadataCandidate]
    ) -> Mapping[MetadataCandidate, LibraryTarget]:
        """The candidates the library holds under their own id, and the title each is."""

        held: dict[MetadataCandidate, LibraryTarget] = {}
        for kind, binding in self._kinds.items():
            mine = [candidate for candidate in candidates if candidate.kind is kind]
            if not mine:
                continue
            found = self._held(binding.owner, {candidate.identifier for candidate in mine})
            held.update(
                (candidate, found[candidate.identifier])
                for candidate in mine
                if candidate.identifier in found
            )
        return held

    def add(
        self,
        kind: str,
        identifier: MetadataIdentifier,
        *,
        root_folder_key: str,
        profile_key: str,
        monitored: bool = True,
        path: str | None = None,
        availability: str | None = None,
        monitor: str | None = None,
        numbering: str | None = None,
    ) -> AddedTarget:
        binding = self._binding(kind)
        self._require_enabled(binding.owner)
        choices = binding.monitoring_choices or {}
        if monitor is not None and monitor not in choices:
            raise ValueError(
                f"monitor must be one of: {', '.join(choices)}"
                if choices
                else f"a {kind} has no choice of items to monitor"
            )
        self._prepare(binding, kind, numbering)
        # What a search marks as held is what an add answers with: a title from
        # an upstream host has a key its ids would not build again.
        held = self._held(binding.owner, (identifier,)).get(identifier)
        if held is not None:
            return AddedTarget(held, kind, created=False)
        add = None
        if availability is not None:
            # Chosen before the lookup, so a refused stage costs no provider call,
            # and committed by the add itself, so no target lands without it.
            stages = binding.availability_adds or {}
            if not stages:
                raise ValueError(f"a {kind} has no minimum availability")
            add = stages.get(availability)
            if add is None:
                raise ValueError(f"minimum availability must be one of: {', '.join(stages)}")
        title = self.resolve(kind, identifier, numbering=numbering)
        if add is not None:
            title = replace(title, add=add)
        item_monitoring = (
            True if monitor is None else choices[monitor](title.metadata, self._now().date())
        )
        return self.place(
            title,
            root_folder_key=root_folder_key,
            profile_key=profile_key,
            monitored=monitored,
            item_monitoring=item_monitoring,
            path=path,
        )

    @staticmethod
    def _prepare(
        binding: KindBinding, kind: str, numbering: str | None
    ) -> Callable[[MetadataResult], MetadataAdd] | None:
        """What readies the kind's add, for the numbering if one is stated."""

        if numbering is None:
            return binding.prepare
        choices = binding.numbering_prepares or {}
        if not choices:
            raise ValueError(f"a {kind} has no choice of numbering")
        prepare = choices.get(numbering)
        if prepare is None:
            raise ValueError(f"numbering must be one of: {', '.join(choices)}")
        return prepare

    def resolve(
        self,
        kind: str,
        identifier: MetadataIdentifier,
        *,
        answers: AnswerCache | None = None,
        numbering: str | None = None,
        defer_prepare: bool = False,
    ) -> ResolvedTitle:
        """Look a title up and fetch all its add needs; nothing is written.

        Without a ``numbering`` the kind's own proposal from metadata applies.
        ``answers`` is as for ``MetadataProviderService.resolve_with_provider``.
        When ``defer_prepare`` is true, auxiliary network enrichment (such as
        scene numbering) is skipped in favor of ``quick_add`` + ``after_quick_add``.
        """

        binding = self._binding(kind)
        self._require_enabled(binding.owner)
        prepare = (
            None
            if (defer_prepare and numbering is None)
            else self._prepare(binding, kind, numbering)
        )
        provider_key, metadata = self._providers.resolve_with_provider(
            MetadataLookup(MetadataKind(kind), identifier), answers=answers
        )
        if metadata is None:
            raise LookupError(f"no {kind} was found for {identifier.namespace}:{identifier.value}")
        if defer_prepare and numbering is None:
            add = binding.quick_add or binding.add
            after_add = binding.after_quick_add
        else:
            add = binding.add if prepare is None else prepare(metadata)
            after_add = None
        return ResolvedTitle(kind, binding.owner, provider_key, metadata, add, after_add=after_add)

    def place(
        self,
        title: ResolvedTitle,
        *,
        root_folder_key: str,
        profile_key: str,
        monitored: bool = True,
        item_monitoring: bool | Mapping[str, bool] = True,
        path: str | None = None,
        only_free_folder: bool = False,
    ) -> AddedTarget:
        """Commit a resolved title. Asks no network, so it may run inside a write.

        ``only_free_folder`` raises :class:`FolderTaken` rather than file the
        title under a folder another one already uses.
        """

        binding = self._binding(title.kind)
        metadata = title.metadata
        folder = self._root_folders.get(root_folder_key)
        name = (binding.folder or _folder_name)(metadata)
        destination = path or str(PurePosixPath(folder.path) / name)
        if (
            not path
            and binding.disambiguated_folders is not None
            and self._path_in_use is not None
            and self._path_in_use(destination)
        ):
            for alternate in binding.disambiguated_folders(metadata):
                destination = str(PurePosixPath(folder.path) / alternate)
                if not self._path_in_use(destination):
                    break
        if only_free_folder and self._path_in_use is not None and self._path_in_use(destination):
            raise FolderTaken(
                f"no free folder for {title.kind} {metadata.title!r}: "
                f"{destination!r} belongs to another title"
            )
        # Resolved before the write, so an add that finds the target already
        # present can name it without depending on the failed write's result.
        existing = LibraryTarget(title.owner, target_key_from_external_ids(metadata))
        try:
            record = title.add(
                metadata,
                owner=title.owner,
                provider_instance_key=title.provider_key,
                refreshed=self._now(),
                root_folder_key=folder.key,
                profile_key=profile_key,
                path=destination,
                monitored=monitored,
                item_monitoring=item_monitoring,
            )
        except FileExistsError:
            return AddedTarget(existing, title.kind, created=False)
        return AddedTarget(record.target, title.kind, created=True)

    def _requested(self, kinds: Sequence[str]) -> tuple[MetadataKind, ...]:
        if not kinds:
            return self._on()
        resolved: list[MetadataKind] = []
        for name in dict.fromkeys(kinds):
            kind = self._kind(name)
            self._require_enabled(self._kinds[kind].owner)
            resolved.append(kind)
        return tuple(resolved)

    def _kind(self, name: str) -> MetadataKind:
        try:
            kind = MetadataKind(name)
        except ValueError:
            raise LookupError(f"unknown media kind: {name!r}") from None
        if kind not in self._kinds:
            raise LookupError(f"unknown media kind: {name!r}")
        return kind

    def _binding(self, name: str) -> KindBinding:
        return self._kinds[self._kind(name)]


def once_per_title(
    candidates: tuple[MetadataCandidate, ...], held: Mapping[MetadataCandidate, LibraryTarget]
) -> tuple[MetadataCandidate, ...]:
    """One kind's candidates, each title offered from one source only.

    Two sources name one title by ids of their own, so a title and year both
    list is offered from the source asked first, which also answers its lookup
    first. A listed title that is in the library is offered as that, or it would
    look new and be added twice; it is offered once though it may hold the ids
    of both sources. One source's own namesakes all stay, as does a hit without
    a year.
    """

    source: dict[tuple[str, int], str] = {}
    for candidate in sorted(candidates, key=lambda candidate: candidate not in held):
        if candidate.year is not None:
            source.setdefault(
                _name(candidate.title, candidate.year), candidate.identifier.namespace
            )
    offered: list[MetadataCandidate] = []
    owned: set[LibraryTarget] = set()
    for candidate in candidates:
        target = held.get(candidate)
        if target is not None:
            if target in owned:
                continue
            owned.add(target)
        elif (
            candidate.year is not None
            and source[_name(candidate.title, candidate.year)] != candidate.identifier.namespace
        ):
            continue
        offered.append(candidate)
    return tuple(offered)


def normalized_name(title: str) -> str:
    """A title as two sources' spellings of one name compare."""

    return " ".join(title.casefold().split())


def _name(title: str, year: int) -> tuple[str, int]:
    return normalized_name(title), year


def _interleaved(
    answers: Sequence[tuple[MetadataCandidate, ...]], limit: int
) -> tuple[MetadataCandidate, ...]:
    merged: list[MetadataCandidate] = []
    for index in range(max((len(answer) for answer in answers), default=0)):
        for answer in answers:
            if index < len(answer):
                merged.append(answer[index])
                if len(merged) == limit:
                    return tuple(merged)
    return tuple(merged)


def _folder_name(metadata: MetadataResult) -> str:
    """The default folder for a new target: its title, and its year when known."""

    suffix = f" ({metadata.year})" if metadata.year is not None else ""
    return f"{metadata.title}{suffix}"
