"""Values and structural interface for metadata provider plugins."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Protocol, runtime_checkable

from .common import (
    METADATA_PROVIDER_KIND,
    ConfigurationUpgrade,
    PluginManifest,
    ProbeResult,
    non_blank,
)


class MetadataKind(StrEnum):
    MOVIE = "movie"
    SERIES = "series"
    AUDIOBOOK = "audiobook"


@dataclass(frozen=True, slots=True)
class MetadataIdentifier:
    namespace: str
    value: str

    def __post_init__(self) -> None:
        non_blank(self.namespace, "metadata identifier namespace")
        non_blank(self.value, "metadata identifier value")


@dataclass(frozen=True, slots=True)
class MetadataLookup:
    """Direct external-id lookup, independent of any provider's transport."""

    kind: MetadataKind
    identifier: MetadataIdentifier


@dataclass(frozen=True, slots=True)
class MetadataQuery:
    """Free-text discovery, independent of any provider's transport.

    An operator adding a title knows what it is called, not what a provider
    numbers it. ``limit`` is the host's bound on one answer rather than a page
    cursor: discovery exists to be chosen from, so a provider that would return
    thousands of hits returns the best few instead of a collection the caller
    would have to hold.
    """

    kind: MetadataKind
    term: str
    limit: int = 20

    def __post_init__(self) -> None:
        non_blank(self.term, "metadata query term")
        if self.limit < 1:
            raise ValueError("metadata query limit must be positive")


@dataclass(frozen=True, slots=True)
class MetadataCandidate:
    """One search hit: enough to choose from, never enough to add from.

    Deliberately not a :class:`MetadataResult`. A provider's search response is
    a summary — no episode catalog, no release dates, no ratings — and adding
    from one would persist a half-known target. The host looks the chosen
    identifier up before it writes anything.
    """

    kind: MetadataKind
    identifier: MetadataIdentifier
    title: str
    year: int | None = None
    original_title: str = ""
    overview: str = ""
    poster_url: str = ""
    authors: tuple[str, ...] = ()
    narrators: tuple[str, ...] = ()
    abridged: bool | None = None
    rating: float | None = None
    backdrop_url: str = ""

    def __post_init__(self) -> None:
        non_blank(self.title, "metadata candidate title")
        if self.year is not None and self.year < 1:
            raise ValueError("metadata candidate year must be positive")
        if self.rating is not None and self.rating < 0:
            raise ValueError("metadata candidate rating cannot be negative")


class DiscoveryFeed(StrEnum):
    """Named discovery feeds a metadata provider can browse."""

    TRENDING = "trending"
    POPULAR = "popular"
    UPCOMING = "upcoming"
    TOP_RATED = "top_rated"


@dataclass(frozen=True, slots=True)
class MetadataDiscoveryQuery:
    """Paged discovery request for browsing a metadata provider feed."""

    kind: MetadataKind
    feed: DiscoveryFeed
    limit: int = 20
    page: int = 1

    def __post_init__(self) -> None:
        if self.limit < 1:
            raise ValueError("metadata discovery query limit must be positive")
        if self.page < 1:
            raise ValueError("metadata discovery query page must be positive")


@dataclass(frozen=True, slots=True)
class MetadataDiscoveryPage:
    """One page of candidates returned from a discovery browse request."""

    candidates: tuple[MetadataCandidate, ...]
    has_more: bool = False


@runtime_checkable
class DiscoveryMetadataProvider(Protocol):
    """Optional capability for providers that expose paged discovery feeds."""

    def browse(self, request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage: ...


@dataclass(frozen=True, slots=True)
class MetadataBridgeResult:
    """Rich metadata and cross-provider identifiers resolved by an identifier bridge."""

    title: str
    identifiers: tuple[MetadataIdentifier, ...]
    year: int | None = None
    overview: str = ""
    genres: tuple[str, ...] = ()
    runtime_minutes: int | None = None
    rating: float | None = None
    rating_votes: int = 0
    images: tuple[MetadataImage, ...] = ()
    trailer_id: str = ""
    network: str = ""
    status: str = ""

    def __post_init__(self) -> None:
        non_blank(self.title, "metadata bridge result title")
        if not self.identifiers:
            raise ValueError("metadata bridge result requires at least one identifier")
        keys = tuple((item.namespace, item.value) for item in self.identifiers)
        if len(keys) != len(set(keys)):
            raise ValueError("metadata bridge result identifiers must be unique")
        if self.year is not None and self.year < 1:
            raise ValueError("metadata bridge result year must be positive")
        if self.runtime_minutes is not None and self.runtime_minutes < 0:
            raise ValueError("metadata bridge result runtime cannot be negative")
        if self.rating is not None and self.rating < 0:
            raise ValueError("metadata bridge result rating cannot be negative")
        if self.rating_votes < 0:
            raise ValueError("metadata bridge result rating votes cannot be negative")


@runtime_checkable
class IdentifierBridgeProvider(Protocol):
    """Optional capability for providers that bridge external identifiers and rich detail."""

    def bridge_identifier(self, request: MetadataLookup) -> MetadataBridgeResult | None: ...


@dataclass(frozen=True, slots=True)
class MetadataAlternateTitle:
    title: str
    source: str

    def __post_init__(self) -> None:
        non_blank(self.title, "alternate title")
        non_blank(self.source, "alternate title source")


@dataclass(frozen=True, slots=True)
class MetadataImage:
    kind: str
    remote_url: str

    def __post_init__(self) -> None:
        non_blank(self.kind, "metadata image kind")
        non_blank(self.remote_url, "metadata image URL")


@dataclass(frozen=True, slots=True)
class MetadataRating:
    """One source's audience rating of a title.

    ``value`` is on a 0–10 scale, the scale the host sorts and shows ratings
    by; a provider rating on another scale converts before answering.
    ``votes`` is how many ratings make it up, 0 when the source does not say;
    a value of 0 from 0 votes means nobody has rated the title yet.
    """

    source: str
    value: float
    votes: int = 0

    def __post_init__(self) -> None:
        non_blank(self.source, "metadata rating source")
        if self.value < 0 or self.votes < 0:
            raise ValueError("metadata rating value and votes cannot be negative")


@dataclass(frozen=True, slots=True)
class MetadataCredit:
    role: str
    name: str

    def __post_init__(self) -> None:
        non_blank(self.role, "metadata credit role")
        non_blank(self.name, "metadata credit name")


@dataclass(frozen=True, slots=True)
class MetadataCollection:
    title: str
    identifier: MetadataIdentifier
    position: str = ""

    def __post_init__(self) -> None:
        non_blank(self.title, "metadata collection title")


@dataclass(frozen=True, slots=True)
class EpisodeMetadata:
    identifier: MetadataIdentifier
    season: int
    number: int
    title: str
    air_date: date | None = None
    absolute_number: int | None = None
    overview: str = ""
    runtime_minutes: int | None = None
    #: A wide still of the episode, small enough for a list; empty for none.
    image_url: str = ""

    def __post_init__(self) -> None:
        if self.season < 0 or self.number < 0:
            raise ValueError("episode season and number cannot be negative")
        if self.absolute_number is not None and self.absolute_number < 0:
            raise ValueError("episode absolute number cannot be negative")
        if self.runtime_minutes is not None and self.runtime_minutes < 0:
            raise ValueError("episode runtime cannot be negative")


@dataclass(frozen=True, slots=True)
class MetadataResult:
    """Provider-neutral resolved work plus an optional series episode catalog."""

    kind: MetadataKind
    title: str
    identifiers: tuple[MetadataIdentifier, ...]
    original_title: str = ""
    #: The language the work was made in, as an ISO 639 code (``ja``, ``jpn``) or
    #: its English name (``Japanese``); empty when the provider does not say. A
    #: release that names no language is judged as being in it.
    original_language: str = ""
    year: int | None = None
    overview: str = ""
    runtime_minutes: int | None = None
    genres: tuple[str, ...] = ()
    alternate_titles: tuple[MetadataAlternateTitle, ...] = ()
    status: str = ""
    network: str = ""
    theatrical_release: date | None = None
    physical_release: date | None = None
    digital_release: date | None = None
    images: tuple[MetadataImage, ...] = ()
    website: str = ""
    trailer_id: str = ""
    studio: str = ""
    certification: str = ""
    keywords: tuple[str, ...] = ()
    ratings: tuple[MetadataRating, ...] = ()
    collection: MetadataCollection | None = None
    popularity: float | None = None
    episodes: tuple[EpisodeMetadata, ...] = ()
    #: Where the work was produced, as an ISO 3166-1 alpha-2 code (``US``,
    #: ``GB``); empty when the provider does not say.
    original_country: str = ""
    credits: tuple[MetadataCredit, ...] = ()
    publisher: str = ""
    release_date: date | None = None
    abridged: bool | None = None

    def __post_init__(self) -> None:
        non_blank(self.title, "metadata title")
        country = self.original_country
        if country and not (len(country) == 2 and country.isascii() and country.isupper()):
            raise ValueError("metadata original country must be an ISO 3166-1 alpha-2 code")
        if not self.identifiers:
            raise ValueError("metadata result requires at least one identifier")
        keys = tuple((item.namespace, item.value) for item in self.identifiers)
        if len(keys) != len(set(keys)):
            raise ValueError("metadata result identifiers must be unique")
        if self.year is not None and self.year < 1:
            raise ValueError("metadata year must be positive")
        if self.runtime_minutes is not None and self.runtime_minutes < 0:
            raise ValueError("metadata runtime cannot be negative")
        if self.popularity is not None and self.popularity < 0:
            raise ValueError("metadata popularity cannot be negative")
        if self.kind is not MetadataKind.SERIES and self.episodes:
            raise ValueError(f"{self.kind.value} metadata cannot contain episodes")


@dataclass(frozen=True, slots=True)
class MetadataUpdates:
    """Identifiers a metadata provider reports changed since a requested instant.

    ``identifiers`` is the complete set of changed external identifiers in that
    window, or ``None`` when the provider cannot answer cleanly (for example the
    window is too old or too large) and the host should check due titles directly.
    """

    identifiers: tuple[MetadataIdentifier, ...] | None


@runtime_checkable
class IncrementalMetadataProvider(Protocol):
    """Optional capability for providers that can list changed identifiers since an instant."""

    def updated_since(self, since: datetime) -> MetadataUpdates: ...


class MetadataProvider(Protocol):
    def probe(self) -> ProbeResult: ...

    def lookup(self, request: MetadataLookup) -> MetadataResult | None: ...

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]: ...


class MetadataProviderFactory(Protocol):
    """Build an adapter from its normalized configuration.

    Raise ``ValueError`` to refuse a setting: its message is shown to the
    person configuring the plugin, with secret values redacted, so state what
    is wrong without repeating the value. Any other exception is reported only
    as a generic activation failure.
    """

    def __call__(self, configuration: Mapping[str, str], /) -> MetadataProvider: ...


@dataclass(frozen=True, slots=True)
class MetadataProviderDefinition:
    manifest: PluginManifest
    factory: MetadataProviderFactory
    upgrade_configuration: ConfigurationUpgrade | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if self.manifest.kind != METADATA_PROVIDER_KIND:
            raise ValueError(
                "MetadataProvider definitions require a manifest of kind "
                f"{METADATA_PROVIDER_KIND!r}"
            )
