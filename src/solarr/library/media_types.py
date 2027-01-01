"""Internal host registry of built-in media types (ADR-0089).

Lives outside ``solarr.media`` so host composition descriptors can bind
``solarr.discovery`` and ``solarr.library_writes`` without creating an import
cycle back into the pure media-claim package.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from solarr.accounts.service import RequestAllowance
from solarr.acquisition.contract import HostMediaModule
from solarr.library.discovery import KindBinding
from solarr.library.writes import RefreshOutcome
from solarr.media import (
    LibraryTarget,
    NamingScheme,
    NumberingWrite,
    ReleaseReader,
    RequestableModule,
)
from solarr.media_kinds import MediaKindDisabled
from solarr_plugin_api import MetadataKind

__all__ = [
    "BUILTIN_OWNERS",
    "OPTIONAL_OWNERS",
    "REQUEST_DEFAULTS",
    "CoverAspect",
    "DefaultLibraryViews",
    "HostMediaModule",
    "MediaTypeDescriptor",
    "MediaTypeRegistry",
    "RequestDefault",
    "allowances_of",
    "limits_of",
]

CoverAspect = Literal["poster", "square"]


@dataclass(frozen=True, slots=True)
class DefaultLibraryViews:
    """Default Library layout fields for one media kind."""

    table_columns: tuple[str, ...] = ("year", "items", "files", "missing", "monitored")
    list_facts: tuple[str, ...] = ("files", "missing")
    poster_facts: tuple[str, ...] = ()


#: The built-in media owners this host composes. Offline commands that never
#: instantiate a full host registry read the same tuple.
BUILTIN_OWNERS: tuple[str, ...] = ("movie", "tv", "audiobook")
#: Those of them a person switches on, for the same commands.
OPTIONAL_OWNERS: tuple[str, ...] = ("audiobook",)


@dataclass(frozen=True, slots=True)
class RequestDefault:
    """A new requester's allowance for one media type."""

    allowed: bool
    weekly_limit: int | None


#: Each built-in's metadata kind and a new requester's allowance for it, which
#: an offline command stores without composing a host.
REQUEST_DEFAULTS: Mapping[str, tuple[MetadataKind, RequestDefault]] = {
    "movie": (MetadataKind.MOVIE, RequestDefault(True, 5)),
    "tv": (MetadataKind.SERIES, RequestDefault(True, 3)),
    "audiobook": (MetadataKind.AUDIOBOOK, RequestDefault(False, 5)),
}


def allowances_of(
    defaults: Iterable[tuple[MetadataKind, RequestDefault]],
) -> tuple[RequestAllowance, ...]:
    """A new requester's allowances for these kinds."""

    return tuple(
        RequestAllowance(kind.value, default.allowed, default.weekly_limit)
        for kind, default in defaults
    )


def limits_of(defaults: Iterable[tuple[MetadataKind, RequestDefault]]) -> Mapping[str, int | None]:
    """Each kind an allowance can name, with its default weekly limit."""

    return {entry.kind: entry.weekly_limit for entry in allowances_of(defaults)}


@dataclass(frozen=True, slots=True)
class MediaTypeDescriptor:
    """Host composition bindings for one built-in media type."""

    owner: str
    presentation_kind: str
    quality_domain: str
    reader: ReleaseReader
    naming: NamingScheme
    feed_categories: tuple[int, ...]
    metadata_kind: MetadataKind
    build_module: Callable[[str | None], HostMediaModule]
    discovery: KindBinding
    remove_target: Callable[[LibraryTarget], None]
    refresh_target: Callable[..., RefreshOutcome]
    #: What a new requester may ask for of this kind.
    request_default: RequestDefault
    #: What a requester calls requests of this kind, as in "Movie requests".
    request_word: str
    availability_write: Callable[[LibraryTarget, str], None] | None = None
    #: Stores how a title of this kind is numbered; absent where it has no choice.
    numbering_write: NumberingWrite | None = None
    acquisition_enabled: bool = True
    #: A person may switch this kind off, and it starts off.
    optional: bool = False
    #: What a person calls its titles, for a refusal.
    label: str = ""
    #: The key of the metadata source that comes with this kind; "" is none.
    default_source: str = ""
    #: What a media server calls its titles, known without loading a library.
    external_kind: str = ""
    #: A module holding no titles, for what of a title can be asked of its
    #: metadata without reading the library.
    requestable: RequestableModule | None = None
    #: The sorts of title that may be requested into a folder and profile of
    #: their own, as ``requestable`` names them.
    request_variants: tuple[str, ...] = ()
    #: How cover art for this kind should be framed in the UI.
    cover_aspect: CoverAspect = "poster"
    #: Default Library layout fields when browsing this kind.
    default_library_views: DefaultLibraryViews = DefaultLibraryViews()


class MediaTypeRegistry:
    """The lookup table of all media-type composition bindings.

    The bindings never change; which optional kinds are switched on does.
    """

    def __init__(self, descriptors: Sequence[MediaTypeDescriptor]) -> None:
        by_owner: dict[str, MediaTypeDescriptor] = {}
        ordered: list[MediaTypeDescriptor] = []
        for descriptor in descriptors:
            owner = descriptor.owner
            if not owner or not owner.strip() or owner.strip() != owner:
                raise ValueError("media type owner must be a non-empty trimmed string")
            if owner in by_owner:
                raise ValueError(f"duplicate media type owner: {owner!r}")
            if descriptor.quality_domain != descriptor.reader.domain:
                raise ValueError(
                    f"media type {owner!r} quality_domain {descriptor.quality_domain!r} "
                    f"does not match reader domain {descriptor.reader.domain!r}"
                )
            by_owner[owner] = descriptor
            ordered.append(descriptor)
        self._descriptors = tuple(ordered)
        self._by_owner = by_owner
        # Replaced whole, never changed, so a reader on another thread sees one state.
        self._switched_on: frozenset[str] = frozenset()

    def optional(self, owner: str) -> bool:
        return self.get(owner).optional

    def label(self, owner: str) -> str:
        return self.get(owner).label or owner

    def switch(self, owner: str, *, on: bool) -> None:
        """Hold an optional kind as on or off; ``MediaKindSettings`` saves it."""

        self._switched_on = self._switched_on | {owner} if on else self._switched_on - {owner}

    def enabled(self, owner: str) -> bool:
        descriptor = self._by_owner.get(owner)
        if descriptor is None:
            return False
        return not descriptor.optional or owner in self._switched_on

    def external_kinds(self) -> frozenset[str]:
        """What every kind is to a media server, the ones switched off included."""

        return frozenset(descriptor.external_kind for descriptor in self._descriptors)

    def disabled_owners(self) -> frozenset[str]:
        """The kinds that are off, which lists leave out."""

        return frozenset(owner for owner in self.owners if not self.enabled(owner))

    def require_enabled(self, owner: str) -> None:
        """Refuse something new for a kind that is off; unknown owners pass."""

        if owner in self._by_owner and not self.enabled(owner):
            raise MediaKindDisabled(self.label(owner))

    @property
    def owners(self) -> tuple[str, ...]:
        return tuple(descriptor.owner for descriptor in self._descriptors)

    @property
    def descriptors(self) -> tuple[MediaTypeDescriptor, ...]:
        return self._descriptors

    def get(self, owner: str) -> MediaTypeDescriptor:
        try:
            return self._by_owner[owner]
        except KeyError as exc:
            raise LookupError(f"unknown media type owner: {owner!r}") from exc

    def domain_for(self, owner: str) -> str:
        return self.get(owner).quality_domain

    def reader_for(self, owner: str) -> ReleaseReader:
        return self.get(owner).reader

    def naming_schemes(self) -> Mapping[str, NamingScheme]:
        return {descriptor.owner: descriptor.naming for descriptor in self._descriptors}

    def request_limits(self) -> Mapping[str, int | None]:
        """What a request allowance can name, switched-off kinds included."""

        return limits_of((one.metadata_kind, one.request_default) for one in self._descriptors)

    def request_defaults(self) -> tuple[RequestAllowance, ...]:
        """A new requester's allowances: one for each kind that is on."""

        return allowances_of(
            (one.metadata_kind, one.request_default)
            for one in self._descriptors
            if self.enabled(one.owner)
        )

    def of_kind(self, kind: str) -> MediaTypeDescriptor:
        """The media type a ``MetadataKind`` value names; else ``LookupError``."""

        for descriptor in self._descriptors:
            if descriptor.metadata_kind.value == kind:
                return descriptor
        raise LookupError(f"unknown media type: {kind!r}")

    def cover_aspect_for_kind(self, kind: str) -> CoverAspect:
        """The cover frame for a presentation or metadata kind; defaults to ``"poster"``."""

        for descriptor in self._descriptors:
            if kind in (descriptor.presentation_kind, descriptor.metadata_kind.value):
                return descriptor.cover_aspect
        return "poster"

    def discovery_bindings(self) -> Mapping[MetadataKind, KindBinding]:
        return {descriptor.metadata_kind: descriptor.discovery for descriptor in self._descriptors}

    def removers(self) -> Mapping[str, Callable[[LibraryTarget], None]]:
        return {descriptor.owner: descriptor.remove_target for descriptor in self._descriptors}

    def refreshers(self) -> Mapping[str, Callable[..., RefreshOutcome]]:
        return {descriptor.owner: descriptor.refresh_target for descriptor in self._descriptors}

    def availability_writes(self) -> Mapping[str, Callable[[LibraryTarget, str], None]]:
        return {
            descriptor.owner: descriptor.availability_write
            for descriptor in self._descriptors
            if descriptor.availability_write is not None
        }

    def numbering_writes(self) -> Mapping[str, NumberingWrite]:
        return {
            descriptor.owner: descriptor.numbering_write
            for descriptor in self._descriptors
            if descriptor.numbering_write is not None
        }

    def module_for(self, owner: str, key: str | None = None) -> HostMediaModule | None:
        descriptor = self._by_owner.get(owner)
        return None if descriptor is None else descriptor.build_module(key)

    def modules(self) -> tuple[HostMediaModule, ...]:
        """The libraries of the kinds that are on."""

        return tuple(
            descriptor.build_module(None)
            for descriptor in self._descriptors
            if self.enabled(descriptor.owner)
        )

    def all_modules(self) -> tuple[HostMediaModule, ...]:
        """Every kind's library, for what off must not lose."""

        return tuple(descriptor.build_module(None) for descriptor in self._descriptors)

    def acquisition_enabled_for(self, owner: str) -> bool:
        descriptor = self._by_owner.get(owner)
        if descriptor is None or not self.enabled(owner):
            return False
        return descriptor.acquisition_enabled

    def acquirable_modules(self) -> tuple[HostMediaModule, ...]:
        return tuple(
            descriptor.build_module(None)
            for descriptor in self._descriptors
            if self.acquisition_enabled_for(descriptor.owner)
        )
