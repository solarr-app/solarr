"""Values and the structural interface for the Indexer plugin kind."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal, Protocol, runtime_checkable

from .common import INDEXER_KIND, ConfigurationUpgrade, PluginManifest, ProbeResult, non_blank
from .metadata_provider import MetadataIdentifier


@dataclass(frozen=True, slots=True)
class IndexerQuery:
    """A protocol-neutral indexer search request.

    ``query`` is the whole request as free text (``Title S01E05``) and is
    always enough on its own. The remaining fields state the same request in
    parts, for an adapter that can search by them (Newznab ``t=tvsearch``):
    ``title`` alone, a ``season`` and, for one episode, an ``episode`` (none
    for a whole season), and the title's ``identifiers`` (namespaces such as
    ``tvdb``, ``tmdb``, ``imdb``, ``tvmaze``). An adapter that ignores them
    searches ``query`` (additive, contract version 1).

    ``kind`` says what is searched for: ``SEARCH_KIND_TV``,
    ``SEARCH_KIND_ANIME``, ``SEARCH_KIND_MOVIE`` or
    ``SEARCH_KIND_AUDIOBOOK``, or blank when unstated. An audiobook search
    states the book's ``title`` and first ``author`` (additive, contract
    version 1).
    ``categories`` are the kind's default Newznab categories; an adapter that
    keeps its own categories per kind, as upstream's indexer settings do,
    searches those instead, and answers nothing for a kind it is not
    configured to search (additive, contract version 1).

    ``search_title`` is ``title`` with its punctuation and accents cleaned for
    a search engine, for an adapter that sends the title alone. Blank when the
    host did not state one (additive, contract version 1).
    ``respelled`` marks the previous request again with only ``query`` spelled
    another way (``Oceans Eleven`` for ``Ocean's Eleven``). An adapter that
    ignores it searches the text; one that searched the first request by
    identifiers or an exact title answers nothing, while a ``q``-only
    structured search may send the other spelling (additive, contract
    version 1).
    """

    query: str
    categories: tuple[int, ...] = ()
    limit: int = 100
    title: str = ""
    season: int | None = None
    episode: int | None = None
    identifiers: tuple[MetadataIdentifier, ...] = ()
    kind: str = ""
    author: str = ""
    search_title: str = ""
    respelled: bool = False

    def __post_init__(self) -> None:
        non_blank(self.query, "query")
        if self.limit < 1:
            raise ValueError("limit must be positive")
        if self.season is not None and self.season < 0:
            raise ValueError("season must not be negative")
        if self.episode is not None and (self.season is None or self.episode < 0):
            raise ValueError("an episode needs a season and must not be negative")


@dataclass(frozen=True, slots=True)
class FeedRequest:
    """A request for an indexer's most recent releases, without a query.

    ``kind`` names the one search kind the feed is read for, such as
    ``SEARCH_KIND_AUDIOBOOK``; blank for the video feed, which covers several
    (additive, contract version 1).
    """

    categories: tuple[int, ...] = ()
    limit: int = 100
    kind: str = ""

    def __post_init__(self) -> None:
        if self.limit < 1:
            raise ValueError("limit must be positive")


_RELEASE_ASIN_RE = re.compile(r"^B0[A-Z0-9]{8}$")


@dataclass(frozen=True, slots=True)
class Release:
    """Normalized release evidence returned by every Indexer adapter.

    ``protocol`` states what kind of transfer ``download_url`` initiates
    (``"torrent"`` or ``"usenet"`` by convention); it is the indexer's
    knowledge and cannot be inferred from the URL (ADR-0021 Decision 1). It
    is read case-insensitively and kept stripped and case-folded, so
    ``"Torrent "`` is ``"torrent"`` (contract version 1).

    ``peers`` (a torrent's seeders plus leechers) and ``published`` (when the
    indexer says the release was posted, timezone-aware) only order releases
    the profile already considers equal; None means the indexer did not say
    (additive, contract version 1).

    ``categories`` lists Newznab/Torznab positive integer category IDs the
    indexer reported for the release, deduplicated in order; empty when the
    indexer did not state any (additive, contract version 1).

    ``author``, ``book_title`` and ``languages`` are what the indexer states of
    the release apart from its name, as it spells them: ``author`` may name
    several people separated by commas, and ``languages`` holds one name or
    code per entry. Blank or empty when it states none (additive, contract
    version 1). ``lead_narrator`` is a separately credited primary reader,
    ``runtime_minutes`` is an explicitly stated positive duration in minutes,
    ``abridged`` is whether the indexer explicitly states abridged/unabridged,
    and ``asin`` is an explicitly stated Audible ASIN; each defaults to blank
    or None when unstated. ``guid`` is the indexer's release identifier (for
    follow-up lookups such as NFO reads) and ``has_nfo`` is whether the
    indexer explicitly reports an NFO file for the release; ``None`` means
    unstated.
    """

    title: str
    download_url: str
    size: int | None = None
    info_url: str | None = None
    seeders: int | None = None
    protocol: str = field(kw_only=True)
    peers: int | None = field(default=None, kw_only=True)
    published: datetime | None = field(default=None, kw_only=True)
    categories: tuple[int, ...] = field(default=(), kw_only=True)
    author: str = field(default="", kw_only=True)
    book_title: str = field(default="", kw_only=True)
    languages: tuple[str, ...] = field(default=(), kw_only=True)
    lead_narrator: str = field(default="", kw_only=True)
    runtime_minutes: int | None = field(default=None, kw_only=True)
    abridged: bool | None = field(default=None, kw_only=True)
    asin: str = field(default="", kw_only=True)
    guid: str = field(default="", kw_only=True)
    has_nfo: bool | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        non_blank(self.title, "release title")
        non_blank(self.download_url, "download URL")
        non_blank(self.protocol, "release protocol")
        object.__setattr__(self, "protocol", self.protocol.strip().casefold())
        if self.size is not None and self.size < 0:
            raise ValueError("release size cannot be negative")
        if self.published is not None and self.published.tzinfo is None:
            raise ValueError("release publish date must be timezone-aware")
        if not isinstance(self.categories, tuple):
            raise TypeError("release categories must be a tuple of positive integers")
        for category in self.categories:
            if isinstance(category, bool) or not isinstance(category, int):
                raise TypeError("release categories must be positive integers")
            if category < 1:
                raise ValueError("release categories must be positive integers")
        if self.categories:
            object.__setattr__(self, "categories", tuple(dict.fromkeys(self.categories)))
        if not isinstance(self.languages, tuple):
            raise TypeError("release languages must be a tuple of strings")
        if self.runtime_minutes is not None:
            if isinstance(self.runtime_minutes, bool) or not isinstance(self.runtime_minutes, int):
                raise TypeError("release runtime_minutes must be a positive integer")
            if self.runtime_minutes < 1:
                raise ValueError("release runtime_minutes must be a positive integer")
        if self.abridged is not None and not isinstance(self.abridged, bool):
            raise TypeError("release abridged must be a boolean")
        if not isinstance(self.asin, str):
            raise TypeError("release asin must be a string")
        if not isinstance(self.guid, str):
            raise TypeError("release guid must be a string")
        if self.has_nfo is not None and not isinstance(self.has_nfo, bool):
            raise TypeError("release has_nfo must be a boolean")
        cleaned_asin = self.asin.strip().upper()
        if cleaned_asin and _RELEASE_ASIN_RE.fullmatch(cleaned_asin) is None:
            raise ValueError("release asin must be a valid Audible ASIN")
        object.__setattr__(self, "author", self.author.strip())
        object.__setattr__(self, "book_title", self.book_title.strip())
        object.__setattr__(self, "lead_narrator", self.lead_narrator.strip())
        object.__setattr__(self, "asin", cleaned_asin)
        object.__setattr__(self, "guid", self.guid.strip())
        stripped = (language.strip() for language in self.languages)
        object.__setattr__(self, "languages", tuple(dict.fromkeys(filter(None, stripped))))


_RELEASE_NFO_STATUSES = frozenset({"ok", "missing", "unsupported", "rate_limited"})


@dataclass(frozen=True, slots=True)
class ReleaseNfo:
    """Result of reading a release's NFO or detail document from an indexer.

    ``status`` is ``"ok"``, ``"missing"``, ``"unsupported"`` or
    ``"rate_limited"``. An adapter may return raw ``text`` for the host to
    parse, or already-extracted structured facts (or both).
    """

    status: Literal["ok", "missing", "unsupported", "rate_limited"]
    text: str = ""
    retry_after_seconds: float | None = None
    lead_narrator: str = ""
    runtime_minutes: int | None = None
    abridged: bool | None = None
    asin: str = ""

    def __post_init__(self) -> None:
        if self.status not in _RELEASE_NFO_STATUSES:
            raise ValueError(f"unsupported NFO status: {self.status!r}")
        if not isinstance(self.text, str):
            raise TypeError("NFO text must be a string")
        if self.retry_after_seconds is not None:
            if isinstance(self.retry_after_seconds, bool) or not isinstance(
                self.retry_after_seconds, (int, float)
            ):
                raise TypeError("NFO retry_after_seconds must be a number")
            if not math.isfinite(self.retry_after_seconds) or self.retry_after_seconds < 0:
                raise ValueError("NFO retry_after_seconds must be finite and non-negative")
            object.__setattr__(self, "retry_after_seconds", float(self.retry_after_seconds))
        if not isinstance(self.lead_narrator, str):
            raise TypeError("NFO lead_narrator must be a string")
        if self.runtime_minutes is not None:
            if isinstance(self.runtime_minutes, bool) or not isinstance(self.runtime_minutes, int):
                raise TypeError("NFO runtime_minutes must be a positive integer")
            if self.runtime_minutes < 1:
                raise ValueError("NFO runtime_minutes must be a positive integer")
        if self.abridged is not None and not isinstance(self.abridged, bool):
            raise TypeError("NFO abridged must be a boolean")
        if not isinstance(self.asin, str):
            raise TypeError("NFO asin must be a string")
        cleaned_asin = self.asin.strip().upper()
        if cleaned_asin and _RELEASE_ASIN_RE.fullmatch(cleaned_asin) is None:
            raise ValueError("NFO asin must be a valid Audible ASIN")
        object.__setattr__(self, "lead_narrator", self.lead_narrator.strip())
        object.__setattr__(self, "asin", cleaned_asin)


class Indexer(Protocol):
    """The complete Indexer contract."""

    def probe(self) -> ProbeResult: ...

    def search(self, query: IndexerQuery) -> tuple[Release, ...]: ...


@runtime_checkable
class DeadlineAwareIndexer(Protocol):
    """Optional capability required for host-owned automatic searches."""

    def search_with_timeout(self, query: IndexerQuery, timeout: float) -> tuple[Release, ...]: ...


@runtime_checkable
class FeedIndexer(Protocol):
    """Optional capability for reading the recent-releases feed (RSS sync).

    The host reads it only from instances whose manifest declares ``"rss"``.
    ``recent`` must return within ``timeout`` seconds. The host makes the call
    in a separate process, so the adapter must be picklable (the host's
    bounded automatic search requires the same of ``DeadlineAwareIndexer``).
    """

    def recent(self, request: FeedRequest, timeout: float) -> tuple[Release, ...]: ...


@runtime_checkable
class CapabilityCachingIndexer(Protocol):
    """Optional capability: what the indexer supports, read rarely and carried by the host.

    A bounded call runs a fresh copy of the adapter in a separate process, so
    an adapter cannot remember an answer between calls. The host calls
    ``read_capabilities`` under a deadline, in a separate process, at most
    once per ``CAPABILITIES_TTL`` per running instance, and hands its picklable
    answer to ``adopt_capabilities`` on the long-lived adapter, which then
    carries it into every bounded call. When the read fails the host adopts
    ``None``, and the adapter must still search, without the capabilities.
    ``adopt_capabilities`` must not do IO.
    """

    def read_capabilities(self, timeout: float) -> object: ...

    def adopt_capabilities(self, capabilities: object) -> None: ...


@runtime_checkable
class SeedingIndexer(Protocol):
    """Optional capability: the fewest seeders a torrent release from this indexer needs.

    The host refuses a release whose known ``seeders`` is below the answer,
    as upstream's ``TorrentSeedingSpecification`` reads ``MinimumSeeders``
    from a torrent indexer's settings; a release with unknown seeders is
    never refused. ``minimum_seeders`` must not do IO.
    """

    def minimum_seeders(self) -> int: ...


@runtime_checkable
class KindScopedIndexer(Protocol):
    """Optional capability: which search kinds this instance is configured to search.

    The host does not ask an indexer for a kind it declines; an adapter without
    the method is asked for every kind. ``searches`` must not do IO.
    """

    def searches(self, kind: str) -> bool: ...


@runtime_checkable
class NfoIndexer(Protocol):
    """Optional capability: read a release's NFO or detail document under a deadline.

    Adapters that do not implement it are treated as returning
    ``ReleaseNfo("unsupported")``.
    """

    def read_nfo(self, release: Release, timeout: float) -> ReleaseNfo: ...


#: ``IndexerQuery.kind`` values: a standard series, an anime series, a movie, an audiobook.
SEARCH_KIND_TV = "tv"
SEARCH_KIND_ANIME = "anime"
SEARCH_KIND_MOVIE = "movie"
SEARCH_KIND_AUDIOBOOK = "audiobook"

#: How long the host keeps an adopted capabilities answer: upstream's caps cache.
CAPABILITIES_TTL = timedelta(days=7)
#: How soon the host asks again after a capabilities read failed.
CAPABILITIES_RETRY = timedelta(hours=1)


class IndexerFactory(Protocol):
    """Build an adapter from its normalized configuration.

    Raise ``ValueError`` to refuse a setting: its message is shown to the
    person configuring the plugin, with secret values redacted, so state what
    is wrong without repeating the value. Any other exception is reported only
    as a generic activation failure.
    """

    def __call__(self, configuration: Mapping[str, str], /) -> Indexer: ...


@dataclass(frozen=True, slots=True)
class IndexerDefinition:
    manifest: PluginManifest
    factory: IndexerFactory
    upgrade_configuration: ConfigurationUpgrade | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if self.manifest.kind != INDEXER_KIND:
            raise ValueError(f"Indexer definitions require a manifest of kind {INDEXER_KIND!r}")
