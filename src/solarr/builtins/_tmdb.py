"""Official TMDB metadata provider using bearer authentication."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request

from solarr_plugin_api import (
    DiscoveryFeed,
    MetadataAlternateTitle,
    MetadataBridgeResult,
    MetadataCandidate,
    MetadataCastMember,
    MetadataCollection,
    MetadataCollectionDetail,
    MetadataCrewMember,
    MetadataDiscoveryPage,
    MetadataDiscoveryQuery,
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
        # Request w1280 backdrops when the configured base ends with /original so
        # landscape fanart stays under the 5 MiB image cap and avoids evicting posters.
        self._backdrop_base_url = _sized_image_base(self._image_base_url, "w1280")
        self._cast_image_base_url = _sized_image_base(self._image_base_url, "w185")
        self._person_image_base_url = _sized_image_base(self._image_base_url, "w342")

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

    def browse(self, request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage:
        path = _discovery_path(request.kind, request.feed, request.page)
        if path is None:
            return MetadataDiscoveryPage(())
        try:
            payload = self._request(path)
        except MetadataNotFound:
            return MetadataDiscoveryPage(())
        candidates: list[MetadataCandidate] = []
        title_key = "title" if request.kind is MetadataKind.MOVIE else "name"
        original_key = "original_title" if request.kind is MetadataKind.MOVIE else "original_name"
        date_key = "release_date" if request.kind is MetadataKind.MOVIE else "first_air_date"
        for item in objects_value(payload.get("results")):
            tmdb_id = integer_value(item.get("id"))
            title = text_value(item.get(title_key))
            if tmdb_id is None or not title:
                continue
            released = _date(text_value(item.get(date_key)))
            poster = text_value(item.get("poster_path"))
            backdrop = text_value(item.get("backdrop_path"))
            rating, _votes = _rating_pair(item)
            candidates.append(
                MetadataCandidate(
                    request.kind,
                    MetadataIdentifier("tmdb", str(tmdb_id)),
                    title,
                    year=released.year if released is not None else None,
                    original_title=text_value(item.get(original_key)),
                    overview=text_value(item.get("overview")),
                    poster_url=f"{self._image_base_url}{poster}" if poster else "",
                    rating=rating,
                    backdrop_url=f"{self._backdrop_base_url}{backdrop}" if backdrop else "",
                )
            )
            if len(candidates) == request.limit:
                break
        total_pages = integer_value(payload.get("total_pages")) or 0
        return MetadataDiscoveryPage(tuple(candidates), has_more=request.page < total_pages)

    def bridge_identifier(self, request: MetadataLookup) -> MetadataBridgeResult | None:
        if request.kind is not MetadataKind.SERIES or request.identifier.namespace != "tmdb":
            return None
        try:
            payload = self._request(
                f"tv/{quote(request.identifier.value, safe='')}?append_to_response=external_ids,videos"
            )
        except MetadataNotFound:
            return None
        title = text_value(payload.get("name"))
        if not title:
            raise ValueError("TMDB series response has no name")
        tmdb_id = integer_value(payload.get("id"))
        identifiers = [
            MetadataIdentifier(
                "tmdb", str(tmdb_id) if tmdb_id is not None else request.identifier.value
            )
        ]
        external = object_value(payload.get("external_ids"))
        if external is not None:
            tvdb_id = integer_value(external.get("tvdb_id"))
            if tvdb_id is not None and tvdb_id > 0:
                identifiers.append(MetadataIdentifier("tvdb", str(tvdb_id)))
            imdb_id = text_value(external.get("imdb_id"))
            if imdb_id:
                identifiers.append(MetadataIdentifier("imdb", imdb_id))
        first_air_date = _date(text_value(payload.get("first_air_date")))
        rating, votes = _rating_pair(payload)
        return MetadataBridgeResult(
            title,
            tuple(identifiers),
            year=first_air_date.year if first_air_date is not None else None,
            overview=text_value(payload.get("overview")),
            genres=string_tuple(payload.get("genres")),
            runtime_minutes=_episode_runtime(payload.get("episode_run_time")),
            rating=rating,
            rating_votes=votes if rating is not None else 0,
            images=self._images(payload),
            trailer_id=_trailer_id(payload.get("videos")),
            network=next(iter(string_tuple(payload.get("networks"))), ""),
            status=text_value(payload.get("status")),
        )

    def _images(self, payload: Mapping[str, object]) -> tuple[MetadataImage, ...]:
        return tuple(
            MetadataImage(kind, f"{base}{path}")
            for kind, key, base in (
                ("poster", "poster_path", self._image_base_url),
                ("fanart", "backdrop_path", self._backdrop_base_url),
            )
            if (path := text_value(payload.get(key)))
        )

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
        images = self._images(payload)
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

    def _find_tmdb_id(
        self, kind: MetadataKind, identifiers: tuple[MetadataIdentifier, ...]
    ) -> str | None:
        direct = next((item.value for item in identifiers if item.namespace == "tmdb"), None)
        if direct:
            return direct
        result_key = "movie_results" if kind is MetadataKind.MOVIE else "tv_results"
        for namespace, external_source in (("tvdb", "tvdb_id"), ("imdb", "imdb_id")):
            external_id = next(
                (item.value for item in identifiers if item.namespace == namespace), None
            )
            if not external_id:
                continue
            try:
                payload = self._request(
                    f"find/{quote(external_id, safe='')}?external_source={external_source}"
                )
            except MetadataNotFound:
                continue
            for item in objects_value(payload.get(result_key)):
                if item.get("adult") is True:
                    continue
                found = integer_value(item.get("id"))
                if found is not None and found > 0:
                    return str(found)
        return None

    def _explore_candidate(
        self, kind: MetadataKind, item: Mapping[str, object]
    ) -> MetadataCandidate | None:
        if item.get("adult") is True:
            return None
        tmdb_id = integer_value(item.get("id"))
        title_key = "title" if kind is MetadataKind.MOVIE else "name"
        original_key = "original_title" if kind is MetadataKind.MOVIE else "original_name"
        date_key = "release_date" if kind is MetadataKind.MOVIE else "first_air_date"
        title = text_value(item.get(title_key))
        if tmdb_id is None or tmdb_id <= 0 or not title:
            return None
        released = _date(text_value(item.get(date_key)))
        poster = text_value(item.get("poster_path"))
        backdrop = text_value(item.get("backdrop_path"))
        rating, _votes = _rating_pair(item)
        return MetadataCandidate(
            kind,
            MetadataIdentifier("tmdb", str(tmdb_id)),
            title,
            year=released.year if released is not None else None,
            original_title=text_value(item.get(original_key)),
            overview=text_value(item.get("overview")),
            poster_url=f"{self._image_base_url}{poster}" if poster else "",
            rating=rating,
            backdrop_url=f"{self._backdrop_base_url}{backdrop}" if backdrop else "",
        )

    def _explore_candidates(
        self,
        kind: MetadataKind,
        value: object,
        *,
        limit: int = 20,
        exclude: frozenset[str] = frozenset(),
    ) -> tuple[MetadataCandidate, ...]:
        root = object_value(value)
        rows = objects_value(root.get("results")) if root is not None else ()
        seen = set(exclude)
        found: list[MetadataCandidate] = []
        for item in rows:
            candidate = self._explore_candidate(kind, item)
            if candidate is None or candidate.identifier.value in seen:
                continue
            seen.add(candidate.identifier.value)
            found.append(candidate)
            if len(found) == limit:
                break
        return tuple(found)

    def _movie_collection(self, value: object) -> MetadataCollectionDetail | None:
        info = object_value(value)
        if info is None:
            return None
        collection_id = integer_value(info.get("id"))
        fallback_name = text_value(info.get("name"))
        if collection_id is None or collection_id <= 0:
            return None
        try:
            payload = self._request(f"collection/{collection_id}")
        except (MetadataNotFound, OSError, ValueError):
            return None
        title = text_value(payload.get("name")) or fallback_name
        if not title:
            return None
        raw_parts = [
            item for item in objects_value(payload.get("parts")) if item.get("adult") is not True
        ]
        raw_parts.sort(
            key=lambda item: (
                text_value(item.get("release_date")) or "9999-99-99",
                text_value(item.get("title")).casefold(),
            )
        )
        items = tuple(
            candidate
            for item in raw_parts
            if (candidate := self._explore_candidate(MetadataKind.MOVIE, item)) is not None
        )
        return MetadataCollectionDetail(
            title,
            MetadataIdentifier("tmdb", str(collection_id)),
            overview=text_value(payload.get("overview")),
            items=items,
        )

    def explore_title(self, request: MetadataExploreQuery) -> MetadataTitleExplore | None:
        if request.kind not in (MetadataKind.MOVIE, MetadataKind.SERIES):
            return None
        tmdb_id = self._find_tmdb_id(request.kind, request.identifiers)
        if not tmdb_id:
            return None
        if request.kind is MetadataKind.MOVIE:
            return self._explore_movie(tmdb_id)
        return self._explore_series(tmdb_id)

    def _explore_movie(self, tmdb_id: str) -> MetadataTitleExplore | None:
        try:
            payload = self._request(
                f"movie/{quote(tmdb_id, safe='')}?"
                "append_to_response=credits,recommendations,similar,external_ids"
            )
        except MetadataNotFound:
            return None
        resolved_id = integer_value(payload.get("id"))
        page_id = str(resolved_id) if resolved_id is not None and resolved_id > 0 else tmdb_id
        credits_obj = object_value(payload.get("credits")) or {}
        raw_cast = sorted(
            objects_value(credits_obj.get("cast")),
            key=lambda item: integer_value(item.get("order")) or 9999,
        )
        cast = self._tmdb_cast(raw_cast)
        crew = self._tmdb_movie_crew(objects_value(credits_obj.get("crew")))
        recommendations = self._explore_candidates(
            MetadataKind.MOVIE, payload.get("recommendations"), exclude=frozenset({page_id})
        )
        rec_ids = frozenset({page_id, *(item.identifier.value for item in recommendations)})
        similar = self._explore_candidates(
            MetadataKind.MOVIE, payload.get("similar"), exclude=rec_ids
        )
        collection = self._movie_collection(payload.get("belongs_to_collection"))
        external = object_value(payload.get("external_ids")) or {}
        links = _build_external_links(
            tmdb_url=f"https://www.themoviedb.org/movie/{page_id}",
            imdb_id=text_value(external.get("imdb_id")),
            imdb_prefix="title",
            website=text_value(payload.get("homepage")),
        )
        raw_budget = integer_value(payload.get("budget"))
        raw_revenue = integer_value(payload.get("revenue"))
        return MetadataTitleExplore(
            cast=cast,
            crew=crew,
            collection=collection,
            recommendations=recommendations,
            similar=similar,
            tagline=text_value(payload.get("tagline")),
            budget=raw_budget if raw_budget is not None and raw_budget > 0 else None,
            revenue=raw_revenue if raw_revenue is not None and raw_revenue > 0 else None,
            external_links=links,
            original_title=text_value(payload.get("original_title")),
            original_language=text_value(payload.get("original_language")),
            original_country=_origin_country(payload),
        )

    def _explore_series(self, tmdb_id: str) -> MetadataTitleExplore | None:
        try:
            payload = self._request(
                f"tv/{quote(tmdb_id, safe='')}?"
                "append_to_response=aggregate_credits,recommendations,similar,external_ids"
            )
        except MetadataNotFound:
            return None
        resolved_id = integer_value(payload.get("id"))
        page_id = str(resolved_id) if resolved_id is not None and resolved_id > 0 else tmdb_id
        agg = object_value(payload.get("aggregate_credits")) or {}
        raw_cast = sorted(
            objects_value(agg.get("cast")),
            key=lambda item: integer_value(item.get("order")) or 9999,
        )
        cast = self._tmdb_cast(raw_cast, aggregate=True)
        crew = self._tmdb_series_crew(payload.get("created_by"), objects_value(agg.get("crew")))
        recommendations = self._explore_candidates(
            MetadataKind.SERIES, payload.get("recommendations"), exclude=frozenset({page_id})
        )
        rec_ids = frozenset({page_id, *(item.identifier.value for item in recommendations)})
        similar = self._explore_candidates(
            MetadataKind.SERIES, payload.get("similar"), exclude=rec_ids
        )
        external = object_value(payload.get("external_ids")) or {}
        tvdb_id = integer_value(external.get("tvdb_id"))
        links = _build_external_links(
            tmdb_url=f"https://www.themoviedb.org/tv/{page_id}",
            imdb_id=text_value(external.get("imdb_id")),
            imdb_prefix="title",
            tvdb_id=tvdb_id if tvdb_id is not None and tvdb_id > 0 else None,
            website=text_value(payload.get("homepage")),
        )
        return MetadataTitleExplore(
            cast=cast,
            crew=crew,
            recommendations=recommendations,
            similar=similar,
            tagline=text_value(payload.get("tagline")),
            external_links=links,
            original_title=text_value(payload.get("original_name")),
            original_language=text_value(payload.get("original_language")),
            original_country=_origin_country(payload),
        )

    def _tmdb_cast(
        self, rows: Iterable[Mapping[str, object]], *, aggregate: bool = False
    ) -> tuple[MetadataCastMember, ...]:
        seen: set[int] = set()
        cast: list[MetadataCastMember] = []
        for item in rows:
            person_id = integer_value(item.get("id"))
            name = text_value(item.get("name"))
            if person_id is None or person_id <= 0 or not name or person_id in seen:
                continue
            seen.add(person_id)
            profile = text_value(item.get("profile_path"))
            if aggregate:
                character = next(
                    (
                        char
                        for role in objects_value(item.get("roles"))
                        if (char := text_value(role.get("character")))
                    ),
                    "",
                )
                raw_count = integer_value(item.get("total_episode_count"))
                episode_count = raw_count if raw_count is not None and raw_count >= 0 else None
            else:
                character = text_value(item.get("character"))
                episode_count = None
            cast.append(
                MetadataCastMember(
                    MetadataIdentifier("tmdb", str(person_id)),
                    name,
                    character=character,
                    image_url=f"{self._cast_image_base_url}{profile}" if profile else "",
                    episode_count=episode_count,
                )
            )
            if len(cast) == 20:
                break
        return tuple(cast)

    def _tmdb_movie_crew(
        self, rows: Iterable[Mapping[str, object]]
    ) -> tuple[MetadataCrewMember, ...]:
        role_order = {"Director": 0, "Writer": 1, "Screenplay": 2, "Story": 3}
        matched: list[tuple[int, int, str, str, str]] = []
        seen: set[tuple[int, str]] = set()
        for item in rows:
            job = text_value(item.get("job"))
            if job not in role_order:
                continue
            person_id = integer_value(item.get("id"))
            name = text_value(item.get("name"))
            if person_id is None or person_id <= 0 or not name or (person_id, job) in seen:
                continue
            seen.add((person_id, job))
            profile = text_value(item.get("profile_path"))
            matched.append((role_order[job], person_id, name, job, profile))
        matched.sort(key=lambda entry: entry[0])
        return tuple(
            MetadataCrewMember(
                MetadataIdentifier("tmdb", str(person_id)),
                name,
                job,
                image_url=f"{self._cast_image_base_url}{profile}" if profile else "",
            )
            for _, person_id, name, job, profile in matched[:8]
        )

    def _tmdb_series_crew(
        self, created_by: object, rows: Iterable[Mapping[str, object]]
    ) -> tuple[MetadataCrewMember, ...]:
        crew: list[MetadataCrewMember] = []
        seen: set[tuple[int, str]] = set()
        for item in objects_value(created_by):
            person_id = integer_value(item.get("id"))
            name = text_value(item.get("name"))
            if person_id is None or person_id <= 0 or not name or (person_id, "Creator") in seen:
                continue
            seen.add((person_id, "Creator"))
            profile = text_value(item.get("profile_path"))
            crew.append(
                MetadataCrewMember(
                    MetadataIdentifier("tmdb", str(person_id)),
                    name,
                    "Creator",
                    image_url=f"{self._cast_image_base_url}{profile}" if profile else "",
                )
            )
            if len(crew) == 8:
                return tuple(crew)
        if crew:
            return tuple(crew)
        role_order = {"Creator": 0, "Showrunner": 1, "Executive Producer": 2}
        matched: list[tuple[int, int, str, str, str]] = []
        for item in rows:
            person_id = integer_value(item.get("id"))
            name = text_value(item.get("name"))
            if person_id is None or person_id <= 0 or not name:
                continue
            profile = text_value(item.get("profile_path"))
            for job_item in objects_value(item.get("jobs")):
                job = text_value(job_item.get("job"))
                if job not in role_order or (person_id, job) in seen:
                    continue
                seen.add((person_id, job))
                matched.append((role_order[job], person_id, name, job, profile))
        matched.sort(key=lambda entry: entry[0])
        return tuple(
            MetadataCrewMember(
                MetadataIdentifier("tmdb", str(person_id)),
                name,
                job,
                image_url=f"{self._cast_image_base_url}{profile}" if profile else "",
            )
            for _, person_id, name, job, profile in matched[:8]
        )

    def lookup_person(self, request: MetadataPersonLookup) -> MetadataPerson | None:
        if request.identifier.namespace != "tmdb":
            return None
        try:
            payload = self._request(
                f"person/{quote(request.identifier.value, safe='')}?"
                "append_to_response=combined_credits,external_ids"
            )
        except MetadataNotFound:
            return None
        name = text_value(payload.get("name"))
        if not name:
            return None
        person_id = integer_value(payload.get("id"))
        page_id = (
            str(person_id) if person_id is not None and person_id > 0 else request.identifier.value
        )
        profile = text_value(payload.get("profile_path"))
        external = object_value(payload.get("external_ids")) or {}
        links = _build_external_links(
            tmdb_url=f"https://www.themoviedb.org/person/{page_id}",
            imdb_id=text_value(external.get("imdb_id")),
            imdb_prefix="name",
            website=text_value(payload.get("homepage")),
        )
        combined = object_value(payload.get("combined_credits")) or {}
        cast_credits = self._person_credits(
            objects_value(combined.get("cast")), "cast", role_key="character", limit=60
        )
        crew_credits = self._person_credits(
            objects_value(combined.get("crew")), "crew", role_key="job", limit=40
        )
        return MetadataPerson(
            identifier=MetadataIdentifier("tmdb", page_id),
            name=name,
            biography=text_value(payload.get("biography")),
            known_for=text_value(payload.get("known_for_department")),
            birthday=_date(text_value(payload.get("birthday"))),
            deathday=_date(text_value(payload.get("deathday"))),
            place_of_birth=text_value(payload.get("place_of_birth")),
            image_url=f"{self._person_image_base_url}{profile}" if profile else "",
            external_links=links,
            credits=(*cast_credits, *crew_credits),
        )

    def _person_credits(
        self,
        rows: Iterable[Mapping[str, object]],
        department: str,
        *,
        role_key: str,
        limit: int,
    ) -> tuple[MetadataPersonCredit, ...]:
        grouped: dict[
            tuple[MetadataKind, str],
            tuple[MetadataCandidate, list[str], float, int],
        ] = {}
        for item in rows:
            media_type = text_value(item.get("media_type"))
            if media_type == "movie":
                kind = MetadataKind.MOVIE
            elif media_type == "tv":
                kind = MetadataKind.SERIES
            else:
                continue
            candidate = self._explore_candidate(kind, item)
            if candidate is None:
                continue
            key = (kind, candidate.identifier.value)
            role = text_value(item.get(role_key))
            raw_pop = float_value(item.get("popularity"))
            popularity = (
                raw_pop if raw_pop is not None and math.isfinite(raw_pop) and raw_pop >= 0 else 0.0
            )
            votes = max(0, integer_value(item.get("vote_count")) or 0)
            existing = grouped.get(key)
            if existing is None:
                roles = [role] if role else []
                grouped[key] = (candidate, roles, popularity, votes)
            else:
                prev_candidate, roles, prev_pop, prev_votes = existing
                if role and role not in roles:
                    roles.append(role)
                grouped[key] = (
                    prev_candidate,
                    roles,
                    max(prev_pop, popularity),
                    max(prev_votes, votes),
                )
        ordered = sorted(
            grouped.values(),
            key=lambda entry: (entry[2], entry[3]),
            reverse=True,
        )[:limit]
        dept_value = "cast" if department == "cast" else "crew"
        return tuple(
            MetadataPersonCredit(
                candidate,
                dept_value,
                role=", ".join(roles),
                popularity=popularity if popularity > 0 else None,
            )
            for candidate, roles, popularity, _votes in ordered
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


_YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_IMDB_TITLE_ID = re.compile(r"tt\d+")
_IMDB_NAME_ID = re.compile(r"nm\d+")


def _sized_image_base(base_url: str, size: str) -> str:
    return (
        f"{base_url.removesuffix('/original')}/{size}"
        if base_url.endswith("/original")
        else base_url
    )


def _safe_http_url(url: str) -> str:
    if not url:
        return ""
    parsed = urlsplit(url)
    return url if parsed.scheme.lower() in {"http", "https"} and parsed.netloc else ""


def _build_external_links(
    *,
    tmdb_url: str = "",
    imdb_id: str = "",
    imdb_prefix: str = "title",
    tvdb_id: int | None = None,
    website: str = "",
) -> tuple[MetadataExternalLink, ...]:
    links: list[MetadataExternalLink] = []
    imdb_pattern = _IMDB_TITLE_ID if imdb_prefix == "title" else _IMDB_NAME_ID
    if imdb_id and imdb_pattern.fullmatch(imdb_id):
        links.append(MetadataExternalLink("imdb", f"https://www.imdb.com/{imdb_prefix}/{imdb_id}/"))
    if tmdb_url:
        links.append(MetadataExternalLink("tmdb", tmdb_url))
    if tvdb_id is not None and tvdb_id > 0:
        links.append(
            MetadataExternalLink("tvdb", f"https://thetvdb.com/dereferrer/series/{tvdb_id}")
        )
    if safe_site := _safe_http_url(website):
        links.append(MetadataExternalLink("website", safe_site))
    return tuple(links)


def _origin_country(payload: Mapping[str, object]) -> str:
    raw = payload.get("origin_country")
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, str) and len(entry) == 2 and entry.isascii() and entry.isalpha():
                return entry.upper()
    for country in objects_value(payload.get("production_countries")):
        code = text_value(country.get("iso_3166_1")).upper()
        if len(code) == 2 and code.isascii() and code.isalpha():
            return code
    return ""


def _discovery_path(kind: MetadataKind, feed: DiscoveryFeed, page: int) -> str | None:
    if kind is MetadataKind.MOVIE:
        if feed is DiscoveryFeed.TRENDING:
            return f"trending/movie/week?include_adult=false&page={page}"
        if feed is DiscoveryFeed.POPULAR:
            return f"movie/popular?include_adult=false&page={page}"
        if feed is DiscoveryFeed.UPCOMING:
            tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
            return (
                f"discover/movie?primary_release_date.gte={tomorrow}"
                f"&sort_by=popularity.desc&include_adult=false&page={page}"
            )
        if feed is DiscoveryFeed.TOP_RATED:
            return f"movie/top_rated?include_adult=false&page={page}"
    elif kind is MetadataKind.SERIES:
        if feed is DiscoveryFeed.TRENDING:
            return f"trending/tv/week?include_adult=false&page={page}"
        if feed is DiscoveryFeed.POPULAR:
            return f"tv/popular?include_adult=false&page={page}"
        if feed is DiscoveryFeed.UPCOMING:
            tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
            return (
                f"discover/tv?first_air_date.gte={tomorrow}"
                f"&sort_by=popularity.desc&include_adult=false&page={page}"
            )
        if feed is DiscoveryFeed.TOP_RATED:
            return f"tv/top_rated?include_adult=false&page={page}"
    return None


def _rating_pair(payload: Mapping[str, object]) -> tuple[float | None, int]:
    raw_rating = float_value(payload.get("vote_average"))
    votes = max(0, integer_value(payload.get("vote_count")) or 0)
    if (
        raw_rating is None
        or not math.isfinite(raw_rating)
        or raw_rating < 0
        or (raw_rating == 0 and votes == 0)
    ):
        return None, votes
    return raw_rating, votes


def _episode_runtime(value: object) -> int | None:
    if not isinstance(value, list):
        return None
    for item in value:
        minutes = integer_value(item)
        if minutes is not None and minutes >= 0:
            return minutes
    return None


def _trailer_id(value: object) -> str:
    root = object_value(value)
    videos = objects_value(root.get("results")) if root is not None else ()
    for item in videos:
        if text_value(item.get("site")) == "YouTube" and text_value(item.get("type")) == "Trailer":
            raw_key = item.get("key")
            if isinstance(raw_key, str) and _YOUTUBE_ID.fullmatch(raw_key):
                return raw_key
    return ""
