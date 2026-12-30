"""Shared Newznab-shaped XML transport used by the two built-in adapters."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import urlencode
from xml.etree import ElementTree

from solarr_plugin_api import (
    SEARCH_KIND_ANIME,
    SEARCH_KIND_AUDIOBOOK,
    SEARCH_KIND_MOVIE,
    SEARCH_KIND_TV,
    ConfigField,
    FeedRequest,
    IndexerQuery,
    ProbeResult,
    Release,
)

from ._http import credential_urlopen, deadline_budget, read_response, require_http_url

logger = logging.getLogger(__name__)

#: Bound Newznab/Torznab XML responses so a hostile or broken indexer cannot exhaust memory.
_MAX_RESPONSE_BYTES = 16 * 1024 * 1024
#: The longest configurable timeout: a challenge solver behind the indexer may
#: take 60 seconds by default before the indexer itself answers.
_MAX_TIMEOUT = 90.0

_DESCRIPTION_BREAK = re.compile(r"</?(?:p|div|li|br)\b[^<>]*>", re.IGNORECASE)
_DESCRIPTION_TAG = re.compile(r"<[^<>]*>")
_LEAD_NARRATOR = re.compile(
    r"(?:^|[.!?]\s+|\n\s*)(?i:read by|narrated by)\s*:?[^\S\n]*"
    r"(?P<name>[^,.;\n]{3,80})(?=[,.;\n]|$)"
)


def _description_narrator(description: str) -> str:
    """Read an explicit lead credit without treating the whole synopsis as evidence."""

    plain = unescape(_DESCRIPTION_TAG.sub("", _DESCRIPTION_BREAK.sub("\n", description[:8192])))
    for credit in _LEAD_NARRATOR.finditer(plain.strip()):
        name = credit["name"].strip()
        words = name.split()
        if 2 <= len(words) <= 6 and all(
            word[0].isupper() and word.replace("-", "").replace("'", "").replace("’", "").isalpha()
            for word in words
        ):
            return name
    return ""


class NewznabIndexer:
    def __init__(self, configuration: Mapping[str, str], *, protocol: str) -> None:
        label = "Torznab URL" if protocol == "torrent" else "Newznab URL"
        self._url = require_http_url(configuration["url"].strip().rstrip("/"), label)
        self._api_key = configuration["api_key"]
        # Newznab-shaped feeds are conventionally served under /api, but the
        # path is per-indexer configuration, not a constant.
        self._api_path = "/" + configuration.get("api_path", "/api").strip("/")
        self._timeout = min(float(configuration.get("timeout", "10")), _MAX_TIMEOUT)
        self._protocol = protocol
        # Upstream's IndexerDefaults.MINIMUM_SEEDERS for a torrent indexer; a
        # usenet release has no seeders to require.
        self._minimum_seeders = (
            _minimum_seeders(configuration.get("minimum_seeders", "1"))
            if protocol == "torrent"
            else 0
        )
        # Upstream's series, anime and movie indexer categories, by search
        # kind; an empty list means this indexer is not searched for that kind. A kind left out searches the query's own
        # categories.
        self._categories = {
            kind: _categories(configuration[field], field)
            for kind, field in CATEGORY_FIELDS.items()
            if configuration.get(field, "").strip()
        }
        # Kept apart from the video kinds, whose feed request they never join.
        self._audiobook_categories = (
            _categories(configuration[AUDIOBOOK_FIELD], AUDIOBOOK_FIELD)
            if configuration.get(AUDIOBOOK_FIELD, "").strip()
            else _AUDIOBOOK_DEFAULT
        )
        # The caps' tv-search: adopted from the host, or read on the first
        # structured search; None while unknown.
        self._tv_search: tuple[_TvSearch | None] | None = None
        # The caps could not be read: search by text, do not ask again.
        self._caps_unreadable = False

    def _request(self, parameters: Mapping[str, str]) -> bytes:
        query = urlencode({**parameters, "apikey": self._api_key})
        with credential_urlopen(
            f"{self._url}{self._api_path}?{query}", timeout=self._timeout
        ) as response:
            payload = read_response(response, limit=_MAX_RESPONSE_BYTES)
        if len(payload) > _MAX_RESPONSE_BYTES:
            raise ValueError(f"indexer response exceeded {_MAX_RESPONSE_BYTES} bytes")
        return payload

    def minimum_seeders(self) -> int:
        return self._minimum_seeders

    def searches(self, kind: str) -> bool:
        if kind == SEARCH_KIND_AUDIOBOOK:
            return bool(self._audiobook_categories)
        return kind not in self._categories or bool(self._categories[kind])

    def probe(self) -> ProbeResult:
        try:
            root = ElementTree.fromstring(self._request({"t": "caps"}))
        except Exception:  # noqa: BLE001 -- an adapter probe is an error-containment boundary
            return ProbeResult(False, "indexer probe failed")
        error = _error_message(root)
        if error is not None:
            return ProbeResult(False, f"indexer refused request: {error}")
        if root.tag.rsplit("}", 1)[-1] != "caps":
            return ProbeResult(False, "indexer response is not a caps document")
        return ProbeResult(True, "indexer responded")

    def read_capabilities(self, timeout: float) -> _Capabilities:
        """The caps answer, for the host to keep and hand back."""

        with deadline_budget(timeout):
            return _Capabilities(_parse_tv_search(self._request({"t": "caps"})))

    def adopt_capabilities(self, capabilities: object) -> None:
        if isinstance(capabilities, _Capabilities):
            self._tv_search = (capabilities.tv_search,)
            self._caps_unreadable = False
        else:
            self._tv_search = None
            self._caps_unreadable = True

    def search(self, query: IndexerQuery) -> tuple[Release, ...]:
        return self._search(query)

    def search_with_timeout(self, query: IndexerQuery, timeout: float) -> tuple[Release, ...]:
        with deadline_budget(timeout):
            return self._search(query)

    def recent(self, request: FeedRequest, timeout: float) -> tuple[Release, ...]:
        """One page of the newest releases: a search without ``q`` (ADR-0057)."""

        categories = self._feed_categories(request)
        if not categories:
            return ()
        with deadline_budget(timeout):
            return self._read({"t": "search"}, categories, request.limit)

    def _feed_categories(self, request: FeedRequest) -> tuple[int, ...]:
        """Every kind's categories at once, as upstream's ``GetRecentRequests``.

        A kind left unconfigured contributes its Newznab family, so a kind
        configured ``none`` stays out of the feed; with every kind configured
        empty the feed is not read. An indexer with no categories configured
        reads the request's own. The audiobook feed reads the audiobook
        categories.
        """

        if request.kind == SEARCH_KIND_AUDIOBOOK:
            return self._audiobook_categories
        if not self._categories:
            return request.categories
        stated = [
            category
            for kind in CATEGORY_FIELDS
            for category in self._categories.get(kind, _KIND_FAMILIES[kind])
        ]
        return tuple(dict.fromkeys(stated))

    def _search_categories(self, query: IndexerQuery) -> tuple[int, ...] | None:
        """The categories ``query`` is sent with, or None when this indexer skips its kind.

        Upstream's ``GetPagedRequests`` makes no request for an empty list.
        """

        if query.kind == SEARCH_KIND_AUDIOBOOK:
            return self._audiobook_categories or None
        if query.kind not in self._categories:
            return query.categories
        return self._categories[query.kind] or None

    def _search(self, query: IndexerQuery) -> tuple[Release, ...]:
        """A structured ``tvsearch`` where the caps allow it, else the text.

        Upstream's ``NewznabRequestGenerator``: the series identifiers first
        (all supported ones at once when the caps list ``supportedParams``,
        else the first of tvdb, imdb, rid, tvmaze, tmdb), then, only when
        that tier finds nothing or cannot be asked, the title, as ``title``
        when supported else ``q``; ``season`` (``00`` for specials) on both,
        and ``ep`` for one episode. A request this indexer's ``tv-search``
        cannot serve keeps Solarr's free-text ``t=search``, which upstream
        would not send at all. A kind this indexer is configured not to
        search is not sent at all.
        """

        categories = self._search_categories(query)
        if categories is None:
            return ()
        text = {"t": "search", "q": query.query}
        if query.season is None:
            return self._read(text, categories, query.limit)
        caps = self._tv_caps()
        scope = {"season": "00" if query.season == 0 else str(query.season)}
        if query.episode is not None:
            scope["ep"] = str(query.episode)
        if caps is None or not set(scope) <= caps.parameters:
            return self._read(text, categories, query.limit)
        identifiers = caps.identifiers(query)
        titled = caps.titled(query)
        if not identifiers and not titled:
            return self._read(text, categories, query.limit)
        if query.respelled:
            # Structured identifier or exact-title searches already ran on the
            # first query. A q-only tvsearch sends the other spelling (cleaned
            # on a raw engine, as written on a cleaned engine) so neither misses
            # releases spelled the other way.
            if identifiers or "title" in caps.parameters:
                return ()
            other = caps.titled(query, alternate=True)
            if not other or other == titled:
                return ()
            return self._read({"t": "tvsearch", **other, **scope}, categories, query.limit)
        if identifiers:
            releases = self._read(
                {"t": "tvsearch", **identifiers, **scope}, categories, query.limit
            )
            if releases or not titled:
                return releases
        return self._read({"t": "tvsearch", **titled, **scope}, categories, query.limit)

    def _tv_caps(self) -> _TvSearch | None:
        """The indexer's ``tv-search`` capability, read at most once per adapter.

        As upstream's ``NewznabCapabilitiesProvider``: caps without
        ``searching`` mean the Newznab defaults, and a ``tv-search`` absent or
        not available means none. The host reads the caps once per seven days
        and hands them to every bounded search (``CapabilityCachingIndexer``).
        Caps that cannot be fetched or read do not fail the search here,
        unlike upstream: it falls back to Solarr's free text with a warning,
        so an indexer that answered searches before still answers them.
        """

        if self._tv_search is None and not self._caps_unreadable:
            try:
                self._tv_search = (_parse_tv_search(self._request({"t": "caps"})),)
            except Exception as error:  # noqa: BLE001 -- a caps failure degrades, never fails
                logger.warning(
                    "indexer capabilities could not be read, searching by text: %s",
                    _describe(error),
                )
                self._caps_unreadable = True
        if self._tv_search is None:
            return None
        return self._tv_search[0]

    def _read(
        self, parameters: Mapping[str, str], categories: tuple[int, ...], limit: int
    ) -> tuple[Release, ...]:
        requested = {**parameters, "limit": str(limit)}
        if categories:
            requested["cat"] = ",".join(str(category) for category in categories)
        root = ElementTree.fromstring(self._request(requested))
        error = _error_message(root)
        if error is not None:
            raise ValueError(f"indexer returned error: {error}")
        releases: list[Release] = []
        for item in root.findall(".//item")[:limit]:
            title = (item.findtext("title") or "").strip()
            enclosure = next(
                (child for child in item if child.tag.rsplit("}", 1)[-1] == "enclosure"), None
            )
            enclosure_url = (
                (enclosure.attrib.get("url") or "").strip() if enclosure is not None else ""
            )
            enclosure_length = (
                _integer(enclosure.attrib.get("length")) if enclosure is not None else None
            )
            link = (
                (item.findtext("link") or "").strip()
                or enclosure_url
                or (item.findtext("guid") or "").strip()
            )
            if not title or not link:
                continue
            attributes: dict[str, int | None] = {}
            posted: str | None = None
            item_categories: list[int] = []
            # What is stated beside the name: one author attribute may be
            # several joined by commas; each language has its own.
            authors: list[str] = []
            book_title = ""
            languages: list[str] = []
            for child in item:
                tag = child.tag.rsplit("}", 1)[-1]
                if tag == "category":
                    category = _positive_integer(child.text)
                    if category is not None:
                        item_categories.append(category)
                    continue
                if tag != "attr":
                    continue
                name = child.attrib.get("name")
                if name in {"seeders", "peers", "leechers", "size"}:
                    attributes[name] = _integer(child.attrib.get("value"))
                elif name == "category":
                    category = _positive_integer(child.attrib.get("value"))
                    if category is not None:
                        item_categories.append(category)
                elif name == "usenetdate" and self._protocol == "usenet":
                    posted = child.attrib.get("value")
                elif name == "author":
                    authors.append((child.attrib.get("value") or "").strip())
                elif name == "booktitle":
                    book_title = book_title or (child.attrib.get("value") or "").strip()
                elif name == "language":
                    languages.extend((child.attrib.get("value") or "").split(","))
            size_candidates = (
                _integer(item.findtext("size")),
                enclosure_length,
                attributes.get("size"),
            )
            size = next(
                (value for value in size_candidates if value is not None and value > 0), None
            )
            if size is None:
                size = next(
                    (value for value in size_candidates if value is not None and value >= 0), None
                )
            seeders = attributes.get("seeders")
            # Upstream's TorznabRssParser.GetPeers: the peers attribute, else
            # seeders plus leechers when both are stated.
            peers = attributes.get("peers")
            leechers = attributes.get("leechers")
            if peers is None and seeders is not None and leechers is not None:
                peers = seeders + leechers
            releases.append(
                Release(
                    title,
                    link,
                    size=size,
                    info_url=item.findtext("comments"),
                    seeders=seeders,
                    protocol=self._protocol,
                    peers=peers,
                    # NewznabRssParser.GetPublishDate: the usenet post date
                    # when stated, else the item's pubDate.
                    published=_published(posted or item.findtext("pubDate")),
                    categories=tuple(item_categories),
                    author=", ".join(filter(None, authors)),
                    book_title=book_title,
                    lead_narrator=_description_narrator(item.findtext("description") or "")
                    if set(item_categories).intersection(_AUDIOBOOK_DEFAULT) or book_title
                    else "",
                    # NewznabRssParser.GetLanguages: some indexers use an
                    # element instead of the attribute.
                    languages=tuple(filter(str.strip, languages))
                    or tuple((item.findtext("language") or "").split(",")),
                )
            )
        return tuple(releases)


#: Upstream's identifier parameters in the order it picks one: Newznab name by namespace.
_IDENTIFIER_PARAMETERS = (
    ("tvdb", "tvdbid"),
    ("imdb", "imdbid"),
    ("tvrage", "rid"),
    ("tvmaze", "tvmazeid"),
    ("tmdb", "tmdbid"),
)


@dataclass(frozen=True, slots=True)
class _TvSearch:
    """What an indexer's ``tv-search`` accepts, as its caps state it."""

    parameters: frozenset[str]
    #: Whether every supported identifier may be sent at once (``supportedParams`` stated).
    aggregate: bool
    #: ``raw`` sends the title as written; anything else a cleaned title in ``q``.
    engine: str

    def identifiers(self, query: IndexerQuery) -> dict[str, str]:
        known = {identifier.namespace: identifier.value for identifier in query.identifiers}
        usable = [
            (parameter, known[namespace])
            for namespace, parameter in _IDENTIFIER_PARAMETERS
            if parameter in self.parameters and known.get(namespace)
        ]
        # Upstream sends them all only when one besides IMDb is usable.
        if self.aggregate and any(parameter != "imdbid" for parameter, _ in usable):
            return dict(usable)
        return dict(usable[:1])

    def titled(self, query: IndexerQuery, *, alternate: bool = False) -> dict[str, str]:
        title = query.title
        if not title.strip():
            return {}
        if "title" in self.parameters:
            return {"title": title}
        use_raw = (self.engine == "raw") ^ alternate
        text = (title if use_raw else query.search_title or title).strip()
        return {"q": text} if "q" in self.parameters and text else {}


_DEFAULT_TV_SEARCH = _TvSearch(frozenset({"q", "rid", "season", "ep"}), False, "sphinx")


@dataclass(frozen=True, slots=True)
class _Capabilities:
    """The caps answer the host keeps for an instance and hands back."""

    tv_search: _TvSearch | None


def _error_message(root: ElementTree.Element) -> str | None:
    if root.tag.rsplit("}", 1)[-1] != "error":
        return None
    code = (root.attrib.get("code") or "").strip()
    description = (root.attrib.get("description") or "").strip() or "no description"
    return f"{description} (code {code})" if code else description


def _parse_tv_search(answer: bytes) -> _TvSearch | None:
    try:
        root = ElementTree.fromstring(answer)
    except ElementTree.ParseError as error:
        raise ValueError(f"indexer capabilities answer is not XML: {error}") from None
    error = _error_message(root)
    if error is not None:
        # Newznab states a refusal as <error code="100" description="..."/>.
        raise ValueError(f"indexer refused the capabilities request: {error}")
    tag = root.tag.rsplit("}", 1)[-1]
    if tag != "caps":
        raise ValueError("indexer capabilities answer is not a caps document")
    searching = root.find("searching")
    if searching is None:
        return _DEFAULT_TV_SEARCH
    element = searching.find("tv-search")
    if element is None or element.attrib.get("available") != "yes":
        return None
    stated = element.attrib.get("supportedParams")
    engine = element.attrib.get("searchEngine", _DEFAULT_TV_SEARCH.engine)
    if stated is None:
        return _TvSearch(_DEFAULT_TV_SEARCH.parameters, False, engine)
    parameters = frozenset(part.strip() for part in stated.split(",") if part.strip())
    return _TvSearch(parameters, True, engine)


def _describe(error: Exception) -> str:
    """An error as a log line names it: never a request URL, which holds the key.

    The transport's errors (``HTTPError``, ``URLError``, timeouts) and the caps
    parser's name a status or a cause, not the URL; anything else is named by
    its type alone.
    """

    if isinstance(error, (OSError, ValueError)):
        return f"{type(error).__name__}: {error}"
    return type(error).__name__


#: The configuration field holding each search kind's Newznab categories.
CATEGORY_FIELDS = {
    SEARCH_KIND_TV: "tv_categories",
    SEARCH_KIND_ANIME: "anime_categories",
    SEARCH_KIND_MOVIE: "movie_categories",
}
#: The Newznab family an unconfigured kind's feed reads; a parent includes its children.
_KIND_FAMILIES = {SEARCH_KIND_TV: (5000,), SEARCH_KIND_ANIME: (5000,), SEARCH_KIND_MOVIE: (2000,)}
AUDIOBOOK_FIELD = "audiobook_categories"
#: Newznab's Audio/Audiobook.
_AUDIOBOOK_DEFAULT = (3030,)
#: The configured value that turns a search kind off on an indexer.
NO_CATEGORIES = "none"
#: The category fields both built-in manifests declare.
CATEGORY_CONFIG_FIELDS = tuple(
    ConfigField(
        CATEGORY_FIELDS[kind],
        False,
        label=label,
        help=(
            f"Newznab category numbers for {searches}, separated by commas, or "
            f"{NO_CATEGORIES} to never search this indexer for them. Left blank, "
            f"{default}."
        ),
        example=example,
    )
    for kind, label, searches, default, example in (
        (
            SEARCH_KIND_TV,
            "TV categories",
            "series searches",
            "they search every TV category (5000)",
            "5030,5040",
        ),
        (
            SEARCH_KIND_ANIME,
            "Anime categories",
            "anime series searches",
            "they search every TV category (5000)",
            "5070",
        ),
        (
            SEARCH_KIND_MOVIE,
            "Movie categories",
            "movie searches",
            "they search every movie category (2000)",
            "2000",
        ),
    )
) + (
    ConfigField(
        AUDIOBOOK_FIELD,
        False,
        label="Audiobook categories",
        help=(
            "Newznab category numbers for audiobook searches, separated by commas, or "
            f"{NO_CATEGORIES} to never search this indexer for them. Left blank, "
            "they search the audiobook category (3030)."
        ),
        example="3030",
        media_kind="audiobook",
    ),
)


def _categories(value: str, field: str) -> tuple[int, ...]:
    """Comma-separated Newznab category numbers, or ``none`` for no search of that kind."""

    text = value.strip()
    if text.casefold() == NO_CATEGORIES:
        return ()
    categories: list[int] = []
    for part in text.split(","):
        try:
            category = int(part.strip())
        except ValueError:
            category = 0
        if category < 1:
            raise ValueError(
                f"{field}: list Newznab category numbers separated by commas, or {NO_CATEGORIES}"
            )
        categories.append(category)
    return tuple(dict.fromkeys(categories))


def _minimum_seeders(value: str) -> int:
    try:
        minimum = int(value.strip())
    except ValueError:
        minimum = -1
    if minimum < 0:
        raise ValueError("Minimum seeders must be a whole number, 0 or more")
    return minimum


def _published(value: str | None) -> datetime | None:
    """An RFC 2822 or ISO 8601 date; a zoneless one is UTC, an unreadable one unknown."""

    if not value or not value.strip():
        return None
    try:
        published = parsedate_to_datetime(value.strip())
    except (TypeError, ValueError):
        try:
            published = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    return published if published.tzinfo is not None else published.replace(tzinfo=UTC)


def _integer(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _positive_integer(value: str | None) -> int | None:
    if value is None:
        return None
    stripped = value.strip()
    if not (stripped.isascii() and stripped.isdigit()):
        return None
    try:
        parsed = int(stripped)
    except ValueError:
        return None
    return parsed if parsed > 0 else None
