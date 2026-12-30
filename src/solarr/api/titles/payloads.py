"""Native JSON payload projections for titles."""

from __future__ import annotations

from collections.abc import Mapping

from solarr.api.library.payloads import target_details_payload
from solarr.media import MovieRecord, TvRecord
from solarr.media.movie import DEFAULT_MINIMUM_AVAILABILITY
from solarr.storage.details import TargetDetails


def movie_payload(record: MovieRecord, details: TargetDetails | None = None) -> dict[str, object]:
    return {
        "kind": "movie",
        "key": record.target.key,
        "title": record.title,
        "aliases": list(record.aliases),
        "year": record.year,
        "tmdb_id": record.tmdb_id,
        "imdb_id": record.imdb_id,
        "minimum_availability": (record.minimum_availability or DEFAULT_MINIMUM_AVAILABILITY).value,
        "details": target_details_payload(details),
        "editions": [
            {
                "key": edition.item.key,
                "aliases": list(edition.aliases),
                "is_default": edition.is_default,
            }
            for edition in record.editions
        ],
    }


def series_payload(
    record: TvRecord,
    details: TargetDetails | None = None,
    monitored: Mapping[str, bool] | None = None,
) -> dict[str, object]:
    """One series, with the host-owned facts that are not the module's to hold.

    Item monitoring arrives as a mapping rather than on the record because it
    is keyed on the opaque item key: the media-type module owns the episode,
    the host owns whether it wants a better file for it.
    """

    states = monitored or {}
    return {
        "kind": "series",
        "key": record.target.key,
        "title": record.title,
        "aliases": [
            {"title": alias.title, "season": alias.season, "scene_season": alias.scene_season}
            for alias in record.aliases
        ],
        "preferred_shape": (
            record.preferred_shape.value if record.preferred_shape is not None else None
        ),
        "tvdb_id": record.tvdb_id,
        "tmdb_id": record.tmdb_id,
        "imdb_id": record.imdb_id,
        "details": target_details_payload(details),
        "episodes": [
            {
                "key": episode.item.key,
                "season": episode.season,
                "number": episode.number,
                "air_date": episode.air_date.isoformat() if episode.air_date is not None else None,
                "absolute_numbers": list(episode.absolute_numbers),
                "special_absolute_numbers": list(episode.special_absolute_numbers),
                "daily_part": episode.daily_part,
                "monitored": states.get(episode.item.key),
            }
            for episode in record.episodes
        ],
    }
