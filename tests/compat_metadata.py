"""Deterministic metadata provider derived from the captured Overseerr exchange."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from typing import Any, cast

from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    MetadataAlternateTitle,
    MetadataCandidate,
    MetadataCollection,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataRating,
    MetadataResult,
    PluginManifest,
    ProbeResult,
)

from .compat_replay import load


def _captured_movie() -> Mapping[str, Any]:
    exchange = next(
        item
        for item in load(("overseerr_request",))
        if item.operation == "radarr GET /api/v3/movie/lookup"
    )
    values = cast("list[Mapping[str, Any]]", exchange.response_body)
    assert len(values) == 1
    return values[0]


def _day(value: object) -> date | None:
    return None if not value else date.fromisoformat(str(value)[:10])


def captured_blade_runner() -> MetadataResult:
    """Provider-neutral facts extracted from the response the replay verifies."""

    row = _captured_movie()
    ratings = cast("Mapping[str, Mapping[str, Any]]", row["ratings"])
    collection = cast("Mapping[str, Any]", row["collection"])
    return MetadataResult(
        MetadataKind.MOVIE,
        str(row["title"]),
        (
            MetadataIdentifier("tmdb", str(row["tmdbId"])),
            MetadataIdentifier("imdb", str(row["imdbId"])),
        ),
        original_title=str(row["originalTitle"]),
        original_language=cast("Mapping[str, str]", row["originalLanguage"])["name"],
        year=int(row["year"]),
        overview=str(row["overview"]),
        runtime_minutes=int(row["runtime"]),
        genres=tuple(cast("list[str]", row["genres"])),
        alternate_titles=tuple(
            MetadataAlternateTitle(str(item["title"]), str(item["sourceType"]))
            for item in cast("list[Mapping[str, Any]]", row["alternateTitles"])
        ),
        status=str(row["status"]),
        theatrical_release=_day(row["inCinemas"]),
        physical_release=_day(row["physicalRelease"]),
        digital_release=_day(row["digitalRelease"]),
        images=tuple(
            MetadataImage(str(item["coverType"]), str(item["remoteUrl"]))
            for item in cast("list[Mapping[str, Any]]", row["images"])
        ),
        website=str(row["website"]),
        trailer_id=str(row["youTubeTrailerId"]),
        studio=str(row["studio"]),
        certification=str(row["certification"]),
        keywords=tuple(cast("list[str]", row["keywords"])),
        ratings=tuple(
            MetadataRating(source, float(value["value"]), int(value["votes"]))
            for source, value in ratings.items()
        ),
        collection=MetadataCollection(
            str(collection["title"]), MetadataIdentifier("tmdb", str(collection["tmdbId"]))
        ),
        popularity=float(row["popularity"]),
    )


class CapturedMetadataProvider:
    """Return lookup-shaped facts once, then stored-record facts for the add."""

    def __init__(self, _configuration: Mapping[str, str]) -> None:
        self._lookups = 0

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "captured fixture available")

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        if request != MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "78")):
            return None
        self._lookups += 1
        result = captured_blade_runner()
        # Radarr's lookup exposes all provider alternate titles, while the
        # freshly stored movie resource in the same capture exposes none.
        return result if self._lookups == 1 else replace(result, alternate_titles=())

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        """The one captured title, when a term plausibly names it."""

        if request.kind is not MetadataKind.MOVIE:
            return ()
        movie = captured_blade_runner()
        if request.term.casefold() not in movie.title.casefold():
            return ()
        return (
            MetadataCandidate(
                MetadataKind.MOVIE,
                MetadataIdentifier("tmdb", "78"),
                movie.title,
                year=movie.year,
                original_title=movie.original_title,
                overview=movie.overview,
                poster_url=next(
                    (image.remote_url for image in movie.images if image.kind == "poster"), ""
                ),
            ),
        )


definition = MetadataProviderDefinition(
    PluginManifest(
        "test.captured-metadata",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "search", "movie", "tmdb"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    CapturedMetadataProvider,
)
