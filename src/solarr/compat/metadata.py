"""Project provider-neutral metadata into Sonarr/Radarr resource fields.

The provider contract carries facts, never an upstream response document.  This
module is the only place that gives those facts *arr's key spellings and media
cover URLs (ADR-0029 Decision 1).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import PurePosixPath
from typing import cast

from solarr.compat.naming import clean_title, movie_slug
from solarr.compat.specifications import LANGUAGE_IDS
from solarr.quality.languages import original_language
from solarr_plugin_api import EpisodeMetadata, MetadataImage, MetadataResult


def identifier(metadata: MetadataResult, namespace: str) -> str:
    return next((item.value for item in metadata.identifiers if item.namespace == namespace), "")


#: A movie with neither a physical nor a digital date reads released this long
#: after its cinema date.
_CINEMA_WINDOW_DAYS = 90


def radarr_movie_status(metadata: MetadataResult, now: datetime | None = None) -> str:
    """Radarr's ``MovieStatusType`` for a movie's release dates.

    As ``SkyHookProxy.MapMovie`` derives it at Radarr v6.3.0.10514: announced,
    in cinemas once the cinema date has passed, released once a physical or
    digital date is reached or ninety days after the cinema date when neither
    is known. Radarr never reads the provider's own status text, so neither
    does this. ``tba`` and ``deleted`` are never derived: Radarr assigns
    ``deleted`` only when TMDb drops the movie, which this host does not record.
    Radarr stores the value at each refresh; it is derived here at each read.
    """

    moment = datetime.now(UTC) if now is None else now
    utc = moment if moment.tzinfo is UTC else moment.astimezone(UTC)
    day_ord = utc.toordinal()
    after_midnight = (utc.hour | utc.minute | utc.second | utc.microsecond) != 0
    physical = metadata.physical_release
    digital = metadata.digital_release
    if (physical is not None and physical.toordinal() <= day_ord) or (
        digital is not None and digital.toordinal() <= day_ord
    ):
        return "released"
    cinema = metadata.theatrical_release
    if cinema is not None:
        threshold = day_ord if after_midnight else day_ord - 1
        cinema_ord = cinema.toordinal()
        if cinema_ord <= threshold:
            if (
                physical is None
                and digital is None
                and cinema_ord + _CINEMA_WINDOW_DAYS <= threshold
            ):
                return "released"
            return "inCinemas"
    return "announced"


def movie_lookup_payload(metadata: MetadataResult) -> dict[str, object]:
    """One Radarr movie-lookup candidate, before any host record exists."""

    tmdb = _integer(identifier(metadata, "tmdb"))
    imdb = identifier(metadata, "imdb")
    theatrical = _instant(metadata.theatrical_release)
    physical = _instant(metadata.physical_release)
    digital = _instant(metadata.digital_release)
    return {
        "title": metadata.title,
        "originalTitle": metadata.original_title or metadata.title,
        "originalLanguage": _language(metadata.original_language),
        "alternateTitles": [
            {"sourceType": item.source, "movieMetadataId": 0, "title": item.title}
            for item in metadata.alternate_titles
        ],
        "secondaryYearSourceId": 0,
        "sortTitle": metadata.title.lower(),
        "status": radarr_movie_status(metadata),
        "overview": metadata.overview,
        "inCinemas": theatrical,
        "physicalRelease": physical,
        "digitalRelease": digital,
        "releaseDate": theatrical or physical or digital,
        "images": [_lookup_image(item) for item in metadata.images],
        "website": metadata.website,
        "remotePoster": _image(metadata, "poster"),
        "year": metadata.year or 0,
        "youTubeTrailerId": metadata.trailer_id,
        "studio": metadata.studio,
        "qualityProfileId": 0,
        "movieFileId": 0,
        "monitored": False,
        "minimumAvailability": "tba",
        "isAvailable": _available(metadata),
        "folderName": "",
        "runtime": metadata.runtime_minutes or 0,
        "cleanTitle": clean_title(metadata.title),
        "imdbId": imdb,
        "tmdbId": tmdb,
        "titleSlug": movie_slug(tmdb or None),
        "folder": _folder(metadata),
        "certification": metadata.certification,
        "genres": list(metadata.genres),
        "keywords": list(metadata.keywords),
        "tags": [],
        "added": "0001-01-01T00:00:00Z",
        "ratings": _ratings(metadata),
        "collection": _collection(metadata),
        "popularity": metadata.popularity or 0,
    }


def series_lookup_payload(metadata: MetadataResult) -> dict[str, object]:
    """One Sonarr series-lookup candidate, before any host record exists."""

    tvdb = _integer(identifier(metadata, "tvdb"))
    aired = tuple(episode.air_date for episode in metadata.episodes if episode.air_date is not None)
    seasons = sorted({episode.season for episode in metadata.episodes})
    return {
        "addOptions": {
            "ignoreEpisodesWithFiles": False,
            "ignoreEpisodesWithoutFiles": False,
            "monitor": "all",
            "searchForMissingEpisodes": False,
            "searchForCutoffUnmetEpisodes": False,
        },
        "added": "0001-01-01T00:00:00Z",
        "airTime": "",
        "alternateTitles": [],
        "certification": metadata.certification,
        "cleanTitle": clean_title(metadata.title),
        "ended": False,
        "episodesChanged": False,
        "firstAired": _instant(min(aired)) if aired else "",
        "folder": _folder(metadata),
        "genres": list(metadata.genres),
        "id": 0,
        "images": [_lookup_image(item) for item in metadata.images],
        "imdbId": identifier(metadata, "imdb"),
        "languageProfileId": 1,
        "lastAired": _instant(max(aired)) if aired else "",
        "monitorNewItems": "all",
        "monitored": False,
        "network": metadata.network,
        "nextAiring": "",
        "originalLanguage": _language(metadata.original_language),
        "overview": metadata.overview,
        "path": "",
        "previousAiring": "",
        "profileName": "",
        "qualityProfileId": 0,
        "ratings": _ratings(metadata),
        "remotePoster": _image(metadata, "poster"),
        "rootFolderPath": "",
        "runtime": metadata.runtime_minutes or 0,
        "seasonFolder": True,
        "seasons": [{"seasonNumber": season, "monitored": False} for season in seasons],
        "seriesType": "standard",
        "sortTitle": metadata.title.lower(),
        "statistics": {},
        "status": metadata.status,
        "tags": [],
        "title": metadata.title,
        "titleSlug": str(tvdb),
        "tmdbId": _integer(identifier(metadata, "tmdb")),
        "tvMazeId": 0,
        "tvRageId": 0,
        "tvdbId": tvdb,
        "useSceneNumbering": False,
        "year": metadata.year or 0,
    }


def apply_movie_metadata(
    payload: dict[str, object],
    metadata: MetadataResult,
    *,
    stored: bool = True,
    now: datetime | None = None,
) -> dict[str, object]:
    """Fill a normal movie projection without replacing host-owned fields."""

    remote_id = cast(int, payload.get("id", 0))
    theatrical = _instant(metadata.theatrical_release)
    physical = _instant(metadata.physical_release)
    digital = _instant(metadata.digital_release)
    payload.update(
        {
            "originalTitle": metadata.original_title or metadata.title,
            "originalLanguage": _language(metadata.original_language),
            "alternateTitles": [
                {"sourceType": item.source, "movieMetadataId": 0, "title": item.title}
                for item in metadata.alternate_titles
            ],
            "status": radarr_movie_status(metadata, now=now),
            "overview": metadata.overview,
            "inCinemas": theatrical,
            "physicalRelease": physical,
            "digitalRelease": digital,
            # A stored movie's availability gate is normally release-oriented;
            # the captured lookup uses the theatrical date instead.
            "releaseDate": physical or digital or theatrical,
            "images": [_stored_image(item, remote_id) for item in metadata.images],
            "website": metadata.website,
            "youTubeTrailerId": metadata.trailer_id,
            "studio": metadata.studio,
            "runtime": metadata.runtime_minutes or 0,
            "certification": metadata.certification,
            "genres": list(metadata.genres),
            "keywords": list(metadata.keywords),
            "ratings": _ratings(metadata),
            "collection": _collection(metadata),
            "popularity": metadata.popularity or 0,
        }
    )
    if not stored:
        payload["releaseDate"] = theatrical
    return payload


def apply_series_metadata(
    payload: dict[str, object], metadata: MetadataResult
) -> dict[str, object]:
    """Fill provider-owned fields on a normal Sonarr series projection."""

    aired = tuple(episode.air_date for episode in metadata.episodes if episode.air_date is not None)
    ended = metadata.status.casefold() in {"ended", "canceled", "cancelled"}
    payload.update(
        {
            "status": metadata.status,
            "ended": ended,
            "overview": metadata.overview,
            "network": metadata.network,
            "images": [
                _stored_image(item, cast(int, payload.get("id", 0))) for item in metadata.images
            ],
            "originalLanguage": _language(metadata.original_language),
            "year": metadata.year or (min(aired).year if aired else 0),
            "runtime": metadata.runtime_minutes or 0,
            "firstAired": _instant(min(aired)) if aired else "",
            "lastAired": _instant(max(aired)) if aired else "",
            "certification": metadata.certification,
            "genres": list(metadata.genres),
        }
    )
    if metadata.ratings:
        primary = metadata.ratings[0]
        payload["ratings"] = {"votes": primary.votes, "value": primary.value}
    return payload


def apply_episode_metadata(
    payload: dict[str, object], metadata: EpisodeMetadata
) -> dict[str, object]:
    """Fill provider-owned fields on a normal Sonarr episode projection."""

    payload.update(
        {
            "tvdbId": _integer(metadata.identifier.value)
            if metadata.identifier.namespace == "tvdb"
            else 0,
            "title": metadata.title,
            "airDateUtc": _instant(metadata.air_date),
            "runtime": metadata.runtime_minutes or 0,
            "overview": metadata.overview,
        }
    )
    return payload


def _language(name: str) -> dict[str, object]:
    # Providers state a code or a name; upstream answers its own id and name. A
    # language outside the pinned id table keeps its name under Unknown's id, 0.
    language = original_language(name)
    if language is None:
        return {"id": 0, "name": name}
    identifier = next((key for key, value in LANGUAGE_IDS.items() if value is language), 0)
    return {"id": identifier, "name": language.value.replace("-", " ").title()}


def _instant(value: date | None) -> str:
    return "" if value is None else f"{value.isoformat()}T00:00:00Z"


def _integer(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        return 0


def _folder(metadata: MetadataResult) -> str:
    suffix = f" ({metadata.year})" if metadata.year is not None else ""
    return f"{metadata.title}{suffix}"


def _available(metadata: MetadataResult) -> bool:
    today = datetime.now(UTC).date()
    dates = tuple(
        value
        for value in (
            metadata.theatrical_release,
            metadata.physical_release,
            metadata.digital_release,
        )
        if value is not None
    )
    return bool(dates) and min(dates) <= today


def _image(metadata: MetadataResult, kind: str) -> str:
    return next((item.remote_url for item in metadata.images if item.kind == kind), "")


def _lookup_image(image: MetadataImage) -> dict[str, str]:
    digest = sha256(image.remote_url.encode()).hexdigest()
    name = PurePosixPath(image.remote_url).name
    return {
        "coverType": image.kind,
        "url": f"/MediaCoverProxy/{digest}/{name}",
        "remoteUrl": image.remote_url,
    }


def _url_suffix(url: str) -> str:
    _, _, name = url.rstrip("/").rpartition("/")
    if name == ".":
        return PurePosixPath(url).suffix
    dot = name.rfind(".")
    return name[dot:] if 0 < dot < len(name) - 1 else ""


def _stored_image(image: MetadataImage, remote_id: int) -> dict[str, str]:
    suffix = _url_suffix(image.remote_url) or ".jpg"
    return {
        "coverType": image.kind,
        "url": f"/MediaCover/{remote_id}/{image.kind}{suffix}",
        "remoteUrl": image.remote_url,
    }


def _ratings(metadata: MetadataResult) -> dict[str, dict[str, object]]:
    return {
        item.source: {"votes": item.votes, "value": item.value, "type": "user"}
        for item in metadata.ratings
    }


def _collection(metadata: MetadataResult) -> dict[str, object]:
    collection = metadata.collection
    if collection is None:
        return {}
    return {
        "title": collection.title,
        f"{collection.identifier.namespace}Id": _integer(collection.identifier.value),
    }
