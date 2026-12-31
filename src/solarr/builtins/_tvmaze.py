"""Keyless TVmaze metadata provider.

TVmaze is the one mainstream series source that needs no credential at all:
no key, no registration, no login. It exists here so a fresh install resolves
series before an operator has signed up for anything, and so the host has a
provider to fall back on when a keyed one is rate-limited or unconfigured.

The trade against TVDB is breadth of artwork and no absolute numbering, not
correctness of the catalog.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from html import unescape
from urllib.parse import quote
from urllib.request import Request

from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataAlternateTitle,
    MetadataCandidate,
    MetadataCastMember,
    MetadataCrewMember,
    MetadataExploreQuery,
    MetadataExternalLink,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
    MetadataPerson,
    MetadataPersonCredit,
    MetadataPersonLookup,
    MetadataQuery,
    MetadataRating,
    MetadataResult,
    MetadataTitleExplore,
    ProbeResult,
)

from ._http import require_http_url
from ._metadata_http import (
    JsonObject,
    MetadataNotFound,
    float_value,
    integer_value,
    json_array_request,
    json_request,
    object_value,
    objects_value,
    string_tuple,
    text_value,
)

# TVmaze names an external id by the site it came from; the host names it by
# the namespace it stores lookups under.
_EXTERNAL_NAMESPACES = {"thetvdb": "tvdb", "imdb": "imdb"}
_LOOKUP_PARAMETERS = {"tvdb": "thetvdb", "imdb": "imdb"}
#: The parts of a show its own record leaves out, read in the same request.
_EMBED = "embed%5B%5D=episodes&embed%5B%5D=akas"
_EXPLORE_EMBED = "embed%5B%5D=cast&embed%5B%5D=crew"
_IMDB_TITLE_ID = re.compile(r"tt\d+")
_IMDB_NAME_ID = re.compile(r"nm\d+")
_CREW_ROLES = frozenset({"Creator", "Showrunner", "Executive Producer", "Director", "Writer"})
_TAGS = re.compile(r"<[^>]+>")


class TvmazeMetadataProvider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._base_url = require_http_url(
            configuration.get("base_url", "https://api.tvmaze.com"), "TVmaze base URL"
        ).rstrip("/")
        self._timeout = float(configuration.get("timeout", "10"))

    def _get(self, path: str) -> JsonObject:
        return json_request(self._request(path), timeout=self._timeout)

    def _get_array(self, path: str) -> tuple[JsonObject, ...]:
        return json_array_request(self._request(path), timeout=self._timeout)

    def _request(self, path: str) -> Request:
        return Request(
            f"{self._base_url}/{path.lstrip('/')}", headers={"Accept": "application/json"}
        )

    def probe(self) -> ProbeResult:
        try:
            self._get("shows/1")
        except Exception:  # noqa: BLE001 -- adapter probe contains its transport errors
            return ProbeResult(False, "TVmaze probe failed")
        return ProbeResult(True, "TVmaze responded")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        if request.kind is not MetadataKind.SERIES:
            return ()
        try:
            rows = self._get_array(f"search/shows?q={quote(request.term, safe='')}")
        except MetadataNotFound:
            return ()
        candidates: list[MetadataCandidate] = []
        for row in rows:
            # Each hit wraps the show under `show` alongside a match score.
            show = object_value(row.get("show"))
            if show is None:
                continue
            identifier = integer_value(show.get("id"))
            title = text_value(show.get("name"))
            if identifier is None or not title:
                continue
            premiered = _date(text_value(show.get("premiered")))
            candidates.append(
                MetadataCandidate(
                    MetadataKind.SERIES,
                    MetadataIdentifier("tvmaze", str(identifier)),
                    title,
                    year=premiered.year if premiered is not None else None,
                    overview=_plain_text(show.get("summary")),
                    poster_url=_image(show.get("image")),
                )
            )
            if len(candidates) == request.limit:
                break
        return tuple(candidates)

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        if request.kind is not MetadataKind.SERIES:
            return None
        try:
            show = self._resolve(request.identifier)
        except MetadataNotFound:
            return None
        if show is None:
            return None
        title = text_value(show.get("name"))
        if not title:
            raise ValueError("TVmaze show response has no name")
        identifier = integer_value(show.get("id"))
        if identifier is None:
            raise ValueError("TVmaze show response has no id")
        premiered = _date(text_value(show.get("premiered")))
        poster = _image(show.get("image"))
        rating = float_value((object_value(show.get("rating")) or {}).get("average"))
        country = _country(show)
        embedded = object_value(show.get("_embedded")) or {}
        return MetadataResult(
            MetadataKind.SERIES,
            title,
            _identifiers(identifier, show.get("externals")),
            original_language=text_value(show.get("language")),
            year=premiered.year if premiered is not None else None,
            overview=_plain_text(show.get("summary")),
            # `runtime` is the slot length of a typical episode and is absent
            # for shows with no fixed one; `averageRuntime` is derived from the
            # catalog and survives that, so it leads.
            runtime_minutes=integer_value(show.get("averageRuntime"))
            or integer_value(show.get("runtime")),
            genres=_genres(show),
            status=text_value(show.get("status")),
            network=_channel(show),
            original_country=country,
            alternate_titles=_alternate_titles(embedded.get("akas"), country),
            images=(MetadataImage("poster", poster),) if poster else (),
            website=text_value(show.get("officialSite")),
            ratings=(MetadataRating("tvmaze", rating),) if rating is not None else (),
            episodes=tuple(
                episode
                for value in objects_value(embedded.get("episodes"))
                if (episode := _episode(value)) is not None
            ),
        )

    def _resolve(self, identifier: MetadataIdentifier, *, embed: str = _EMBED) -> JsonObject | None:
        """Read the full show, translating an external id through TVmaze first.

        `/lookup/shows` answers external ids but takes no `embed`, so an
        external lookup costs the extra hop to the numbered show rather than
        returning a series with no episode catalog.
        """

        value = quote(identifier.value, safe="")
        if identifier.namespace == "tvmaze":
            return self._get(f"shows/{value}?{embed}")
        parameter = _LOOKUP_PARAMETERS.get(identifier.namespace)
        if parameter is None:
            return None
        found = integer_value(self._get(f"lookup/shows?{parameter}={value}").get("id"))
        if found is None:
            return None
        return self._get(f"shows/{found}?{embed}")

    def explore_title(self, request: MetadataExploreQuery) -> MetadataTitleExplore | None:
        if request.kind is not MetadataKind.SERIES:
            return None
        show: JsonObject | None = None
        for identifier in sorted(
            request.identifiers,
            key=lambda item: 0 if item.namespace == "tvmaze" else 1,
        ):
            if identifier.namespace != "tvmaze" and identifier.namespace not in _LOOKUP_PARAMETERS:
                continue
            try:
                show = self._resolve(identifier, embed=_EXPLORE_EMBED)
            except MetadataNotFound:
                continue
            if show is not None:
                break
        if show is None:
            return None
        embedded = object_value(show.get("_embedded")) or {}
        cast: list[MetadataCastMember] = []
        seen_cast: set[int] = set()
        for row in objects_value(embedded.get("cast")):
            person = object_value(row.get("person"))
            if person is None:
                continue
            person_id = integer_value(person.get("id"))
            name = text_value(person.get("name"))
            if person_id is None or person_id <= 0 or not name or person_id in seen_cast:
                continue
            seen_cast.add(person_id)
            character = text_value((object_value(row.get("character")) or {}).get("name"))
            cast.append(
                MetadataCastMember(
                    MetadataIdentifier("tvmaze", str(person_id)),
                    name,
                    character=character,
                    image_url=_image(person.get("image")),
                )
            )
            if len(cast) == 20:
                break
        crew: list[MetadataCrewMember] = []
        seen_crew: set[tuple[int, str]] = set()
        for row in objects_value(embedded.get("crew")):
            role = text_value(row.get("type"))
            if role not in _CREW_ROLES:
                continue
            person = object_value(row.get("person"))
            if person is None:
                continue
            person_id = integer_value(person.get("id"))
            name = text_value(person.get("name"))
            if person_id is None or person_id <= 0 or not name or (person_id, role) in seen_crew:
                continue
            seen_crew.add((person_id, role))
            crew.append(
                MetadataCrewMember(
                    MetadataIdentifier("tvmaze", str(person_id)),
                    name,
                    role,
                    image_url=_image(person.get("image")),
                )
            )
            if len(crew) == 8:
                break
        links: list[MetadataExternalLink] = []
        show_id = integer_value(show.get("id"))
        if show_id is not None and show_id > 0:
            links.append(MetadataExternalLink("tvmaze", f"https://www.tvmaze.com/shows/{show_id}"))
        externals = object_value(show.get("externals")) or {}
        imdb = text_value(externals.get("imdb"))
        if imdb and _IMDB_TITLE_ID.fullmatch(imdb):
            links.append(MetadataExternalLink("imdb", f"https://www.imdb.com/title/{imdb}/"))
        tvdb = integer_value(externals.get("thetvdb"))
        if tvdb is not None and tvdb > 0:
            links.append(
                MetadataExternalLink("tvdb", f"https://thetvdb.com/dereferrer/series/{tvdb}")
            )
        official = text_value(show.get("officialSite"))
        if official.startswith(("http://", "https://")):
            links.append(MetadataExternalLink("website", official))
        return MetadataTitleExplore(
            cast=tuple(cast),
            crew=tuple(crew),
            external_links=tuple(links),
            original_language=text_value(show.get("language")),
            original_country=_country(show),
        )

    def lookup_person(self, request: MetadataPersonLookup) -> MetadataPerson | None:
        if request.identifier.namespace != "tvmaze":
            return None
        value = quote(request.identifier.value, safe="")
        try:
            person = self._get(f"people/{value}")
        except MetadataNotFound:
            return None
        name = text_value(person.get("name"))
        if not name:
            return None
        person_id = integer_value(person.get("id"))
        page_id = (
            str(person_id) if person_id is not None and person_id > 0 else request.identifier.value
        )
        try:
            cast_rows = self._get_array(f"people/{value}/castcredits?embed=show")
        except MetadataNotFound:
            cast_rows = ()
        try:
            crew_rows = self._get_array(f"people/{value}/crewcredits?embed=show")
        except MetadataNotFound:
            crew_rows = ()
        credits = (
            *_tvmaze_person_credits(cast_rows, "cast"),
            *_tvmaze_person_credits(crew_rows, "crew"),
        )
        country_name = text_value((object_value(person.get("country")) or {}).get("name"))
        links = (MetadataExternalLink("tvmaze", f"https://www.tvmaze.com/people/{page_id}"),)
        return MetadataPerson(
            identifier=MetadataIdentifier("tvmaze", page_id),
            name=name,
            birthday=_date(text_value(person.get("birthday"))),
            deathday=_date(text_value(person.get("deathday"))),
            place_of_birth=country_name,
            image_url=_image(person.get("image")),
            external_links=links,
            credits=credits,
        )


def _genres(show: JsonObject) -> tuple[str, ...]:
    """The show's genres. TVmaze states "Animation" as its type instead."""

    genres = string_tuple(show.get("genres"))
    animated = text_value(show.get("type")).casefold() == "animation"
    if animated and not any(genre.casefold() == "animation" for genre in genres):
        return (*genres, "Animation")
    return genres


def _identifiers(identifier: int, externals: object) -> tuple[MetadataIdentifier, ...]:
    found = [MetadataIdentifier("tvmaze", str(identifier))]
    mapping = object_value(externals) or {}
    for source, namespace in _EXTERNAL_NAMESPACES.items():
        # TVmaze numbers a TVDB id and spells an IMDb one, and states an
        # unmatched external as null rather than omitting the key.
        number = integer_value(mapping.get(source))
        value = text_value(mapping.get(source)) if number is None else str(number)
        if value:
            found.append(MetadataIdentifier(namespace, value))
    return tuple(found)


def _episode(value: JsonObject) -> EpisodeMetadata | None:
    identifier = integer_value(value.get("id"))
    season = integer_value(value.get("season"))
    number = integer_value(value.get("number"))
    # Specials carry a season but no number, and cannot be numbered here
    # without inventing one the provider does not hold.
    if identifier is None or season is None or number is None:
        return None
    return EpisodeMetadata(
        MetadataIdentifier("tvmaze", str(identifier)),
        season,
        number,
        text_value(value.get("name")),
        air_date=_date(text_value(value.get("airdate"))),
        overview=_plain_text(value.get("summary")),
        runtime_minutes=integer_value(value.get("runtime")),
        image_url=text_value((object_value(value.get("image")) or {}).get("medium")),
    )


def _channel(show: JsonObject) -> str:
    """Name the broadcaster, whichever of the two fields holds it.

    A streaming-first series states its home under `webChannel` and leaves
    `network` null; a broadcast one does the reverse.
    """

    for key in ("network", "webChannel"):
        item = object_value(show.get(key))
        name = text_value(item.get("name")) if item is not None else ""
        if name:
            return name
    return ""


def _country(show: JsonObject) -> str:
    """The broadcaster's country, an ISO 3166-1 alpha-2 code, or nothing.

    TVmaze states it as ``network.country.code``; a web channel bound to one
    country states it the same way, and a global one leaves ``country`` null.
    """

    for key in ("network", "webChannel"):
        code = _country_code((object_value(show.get(key)) or {}).get("country"))
        if code:
            return code
    return ""


def _country_code(value: object) -> str:
    code = text_value((object_value(value) or {}).get("code")).upper()
    return code if len(code) == 2 and code.isascii() and code.isalpha() else ""


def _alternate_titles(akas: object, original_country: str) -> tuple[MetadataAlternateTitle, ...]:
    """Titles from the series' original country, or with no country stated.

    TVmaze names a country where TVDB names a language. A null one is its way
    of saying the original country. The rest are translations, which would
    widen claims and crowd the search cap (ADR-0054). Absent or unreadable
    titles are none: the series is worth having without them.
    """

    titles: list[MetadataAlternateTitle] = []
    for item in objects_value(akas):
        title = text_value(item.get("name"))
        country = item.get("country")
        # An unknown original country is "", which no stated country may match.
        kept = country is None or (original_country and _country_code(country) == original_country)
        if title and kept:
            titles.append(MetadataAlternateTitle(title, "tvmaze"))
    return tuple(titles)


def _image(value: object) -> str:
    item = object_value(value)
    if item is None:
        return ""
    return text_value(item.get("original")) or text_value(item.get("medium"))


def _plain_text(value: object) -> str:
    """Flatten TVmaze's HTML summaries, which the host renders as plain text."""

    return unescape(_TAGS.sub("", text_value(value))).strip()


def _date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _tvmaze_person_credits(
    rows: tuple[JsonObject, ...], department: str
) -> tuple[MetadataPersonCredit, ...]:
    grouped: dict[str, tuple[MetadataCandidate, list[str]]] = {}
    for row in rows:
        show = object_value((object_value(row.get("_embedded")) or {}).get("show"))
        if show is None:
            continue
        show_id = integer_value(show.get("id"))
        title = text_value(show.get("name"))
        if show_id is None or show_id <= 0 or not title:
            continue
        show_key = str(show_id)
        role = text_value(row.get("type"))
        existing = grouped.get(show_key)
        if existing is None:
            premiered = _date(text_value(show.get("premiered")))
            rating = float_value((object_value(show.get("rating")) or {}).get("average"))
            candidate = MetadataCandidate(
                MetadataKind.SERIES,
                MetadataIdentifier("tvmaze", show_key),
                title,
                year=premiered.year if premiered is not None else None,
                overview=_plain_text(show.get("summary")),
                poster_url=_image(show.get("image")),
                rating=rating if rating is not None and rating > 0 else None,
            )
            grouped[show_key] = (candidate, [role] if role else [])
        elif role and role not in existing[1]:
            existing[1].append(role)
    dept_value = "cast" if department == "cast" else "crew"
    return tuple(
        MetadataPersonCredit(candidate, dept_value, role=", ".join(roles))
        for candidate, roles in grouped.values()
    )
