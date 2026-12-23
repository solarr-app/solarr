"""Official TMDB metadata provider using bearer authentication."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request

from solarr_plugin_api import (
    MetadataAlternateTitle,
    MetadataCandidate,
    MetadataCollection,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
    MetadataQuery,
    MetadataRating,
    MetadataResult,
    ProbeResult,
)

from . import _tmdb_shared
from ._http import require_http_url
from ._metadata_http import (
    MetadataNotFound,
    float_value,
    integer_value,
    json_request,
    object_value,
    objects_value,
    string_tuple,
    text_value,
)


class TmdbRefused(Exception):
    """TMDB answered, but turned the credential away; the message says what to do."""


_PERSONAL_REFUSALS = {
    401: "TMDB refused the credential saved for this source.",
    429: "TMDB is limiting requests made with this source's credential. Try again later.",
}
_SHARED_REFUSALS = {
    401: (
        "TMDB refused Solarr's shared access. "
        "Add your own TMDB credential under Settings → Metadata sources."
    ),
    429: (
        "Solarr's shared TMDB access is busy. Try again later, "
        "or add your own TMDB credential under Settings → Metadata sources."
    ),
}


class TmdbMetadataProvider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._token = configuration.get("api_token", "").strip()
        self._api_key = configuration.get("api_key", "").strip()
        self._refusals = _PERSONAL_REFUSALS
        if not self._token and not self._api_key:
            self._token = _tmdb_shared.SHARED_READ_TOKEN
            self._refusals = _SHARED_REFUSALS
        if bool(self._token) == bool(self._api_key):
            raise ValueError("exactly one TMDB API token or API key is required")
        self._base_url = require_http_url(
            configuration.get("base_url", "https://api.themoviedb.org/3"), "TMDB base URL"
        ).rstrip("/")
        self._timeout = float(configuration.get("timeout", "10"))
        self._image_base_url = require_http_url(
            configuration.get("image_base_url", "https://image.tmdb.org/t/p/original"),
            "TMDB image base URL",
        ).rstrip("/")

    def _request(self, path: str) -> dict[str, object]:
        url = f"{self._base_url}/{path.lstrip('/')}"
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        else:
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}{urlencode({'api_key': self._api_key})}"
        try:
            return json_request(
                Request(url, headers=headers),
                timeout=self._timeout,
                credentialed=True,
            )
        except HTTPError as error:
            if (refusal := self._refusals.get(error.code)) is not None:
                raise TmdbRefused(refusal) from None
            raise

    def probe(self) -> ProbeResult:
        try:
            self._request("authentication")
        except TmdbRefused as refused:
            return ProbeResult(False, str(refused))
        except Exception:  # noqa: BLE001 -- adapter probe contains its transport errors
            return ProbeResult(False, "TMDB probe failed")
        return ProbeResult(True, "TMDB responded")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        if request.kind is not MetadataKind.MOVIE:
            return ()
        try:
            payload = self._request(
                f"search/movie?query={quote(request.term, safe='')}&include_adult=false"
            )
        except MetadataNotFound:
            return ()
        candidates: list[MetadataCandidate] = []
        for item in objects_value(payload.get("results")):
            tmdb_id = integer_value(item.get("id"))
            title = text_value(item.get("title"))
            if tmdb_id is None or not title:
                continue
            released = _date(text_value(item.get("release_date")))
            poster = text_value(item.get("poster_path"))
            candidates.append(
                MetadataCandidate(
                    MetadataKind.MOVIE,
                    MetadataIdentifier("tmdb", str(tmdb_id)),
                    title,
                    year=released.year if released is not None else None,
                    original_title=text_value(item.get("original_title")),
                    overview=text_value(item.get("overview")),
                    poster_url=f"{self._image_base_url}{poster}" if poster else "",
                )
            )
            if len(candidates) == request.limit:
                break
        return tuple(candidates)

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        if request.kind is not MetadataKind.MOVIE or request.identifier.namespace != "tmdb":
            return None
        try:
            payload = self._request(
                f"movie/{quote(request.identifier.value, safe='')}?"
                "append_to_response=external_ids,alternative_titles,release_dates,videos,keywords"
            )
        except MetadataNotFound:
            return None
        title = text_value(payload.get("title"))
        if not title:
            raise ValueError("TMDB movie response has no title")
        tmdb_id = integer_value(payload.get("id"))
        identifiers = [
            MetadataIdentifier(
                "tmdb", str(tmdb_id) if tmdb_id is not None else request.identifier.value
            )
        ]
        external = object_value(payload.get("external_ids"))
        imdb_id = text_value(external.get("imdb_id")) if external is not None else ""
        if imdb_id:
            identifiers.append(MetadataIdentifier("imdb", imdb_id))
        release_date = _date(text_value(payload.get("release_date")))
        releases = _release_facts(payload.get("release_dates"))
        collection_value = object_value(payload.get("belongs_to_collection"))
        collection_id = (
            integer_value(collection_value.get("id")) if collection_value is not None else None
        )
        collection_title = (
            text_value(collection_value.get("name")) if collection_value is not None else ""
        )
        collection = (
            MetadataCollection(collection_title, MetadataIdentifier("tmdb", str(collection_id)))
            if collection_id is not None and collection_title
            else None
        )
        images = tuple(
            MetadataImage(kind, f"{self._image_base_url}{path}")
            for kind, key in (("poster", "poster_path"), ("fanart", "backdrop_path"))
            if (path := text_value(payload.get(key)))
        )
        rating_value = float_value(payload.get("vote_average"))
        rating_votes = integer_value(payload.get("vote_count")) or 0
        return MetadataResult(
            MetadataKind.MOVIE,
            title,
            tuple(identifiers),
            original_title=text_value(payload.get("original_title")),
            original_language=text_value(payload.get("original_language")),
            year=release_date.year if release_date is not None else None,
            overview=text_value(payload.get("overview")),
            runtime_minutes=integer_value(payload.get("runtime")),
            genres=string_tuple(payload.get("genres")),
            alternate_titles=tuple(
                MetadataAlternateTitle(title, "tmdb")
                for item in objects_value(
                    (object_value(payload.get("alternative_titles")) or {}).get("titles")
                )
                if (title := text_value(item.get("title")))
            ),
            status=text_value(payload.get("status")),
            theatrical_release=releases[0],
            physical_release=releases[1],
            digital_release=releases[2],
            images=images,
            website=text_value(payload.get("homepage")),
            trailer_id=_trailer_id(payload.get("videos")),
            studio=next(iter(string_tuple(payload.get("production_companies"))), ""),
            certification=releases[3],
            keywords=string_tuple((object_value(payload.get("keywords")) or {}).get("keywords")),
            ratings=(MetadataRating("tmdb", rating_value, rating_votes),)
            if rating_value is not None
            else (),
            collection=collection,
            popularity=float_value(payload.get("popularity")),
        )


def _date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _release_facts(value: object) -> tuple[date | None, date | None, date | None, str]:
    """Theatrical, physical and digital dates, and the certification.

    Read from the preferred country (US, else the first listed). A date that
    country lacks is the earliest of that type in any country, so a film
    released only abroad is still dated (ADR-0060); the certification stays the
    preferred country's.
    """

    root = object_value(value)
    countries = objects_value(root.get("results")) if root is not None else ()
    preferred = next(
        (item for item in countries if text_value(item.get("iso_3166_1")) == "US"),
        countries[0] if countries else None,
    )
    if preferred is None:
        return None, None, None, ""
    theatrical, physical, digital, certification = _country_release_facts(preferred)
    everywhere = [_country_release_facts(item) for item in countries]
    theatrical = theatrical or _earliest(facts[0] for facts in everywhere)
    physical = physical or _earliest(facts[1] for facts in everywhere)
    digital = digital or _earliest(facts[2] for facts in everywhere)
    return theatrical, physical, digital, certification


def _country_release_facts(
    country: dict[str, object],
) -> tuple[date | None, date | None, date | None, str]:
    theatrical: date | None = None
    physical: date | None = None
    digital: date | None = None
    certification = ""
    for item in objects_value(country.get("release_dates")):
        release = _date(text_value(item.get("release_date"))[:10])
        release_type = integer_value(item.get("type"))
        if release_type in (2, 3):
            if release is not None and (theatrical is None or release < theatrical):
                theatrical = release
            certification = certification or text_value(item.get("certification"))
        elif release_type == 4 and digital is None:
            digital = release
        elif release_type == 5 and physical is None:
            physical = release
    return theatrical, physical, digital, certification


def _earliest(values: Iterable[date | None]) -> date | None:
    return min((value for value in values if value is not None), default=None)


def _trailer_id(value: object) -> str:
    root = object_value(value)
    videos = objects_value(root.get("results")) if root is not None else ()
    for item in videos:
        if text_value(item.get("site")) == "YouTube" and text_value(item.get("type")) == "Trailer":
            return text_value(item.get("key"))
    return ""
