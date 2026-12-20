"""A controlled metadata provider covering both media kinds for discovery tests.

One provider that can search and look up a movie *and* a series, so a unified
search has something to unify and both adds go down the real write path. The
facts are fixed rather than fetched: what these tests are about is the host's
search/add contract, not a remote provider's transport.
"""

from __future__ import annotations

from collections.abc import Mapping

from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    EpisodeMetadata,
    MetadataCandidate,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataResult,
    PluginManifest,
    ProbeResult,
)

MOVIE_ID = MetadataIdentifier("tmdb", "78")
SERIES_ID = MetadataIdentifier("tvdb", "81189")


def blade_runner() -> MetadataResult:
    return MetadataResult(
        MetadataKind.MOVIE,
        "Blade Runner",
        (MOVIE_ID, MetadataIdentifier("imdb", "tt0083658")),
        year=1982,
        overview="A blade runner hunts replicants.",
        runtime_minutes=117,
        images=(MetadataImage("poster", "https://images.invalid/78.jpg"),),
    )


def breaking_bad() -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES,
        "Breaking Bad",
        (SERIES_ID,),
        year=2008,
        overview="A chemistry teacher changes careers.",
        images=(MetadataImage("poster", "https://images.invalid/81189.jpg"),),
        episodes=(
            EpisodeMetadata(MetadataIdentifier("tvdb", "349232"), 1, 1, "Pilot"),
            EpisodeMetadata(MetadataIdentifier("tvdb", "349233"), 1, 2, "Cat's in the Bag..."),
        ),
    )


class ControlledMetadataProvider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "controlled provider available")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        term = request.term.casefold()
        found = [
            MetadataCandidate(
                result.kind,
                result.identifiers[0],
                result.title,
                year=result.year,
                overview=result.overview,
                poster_url=f"https://images.invalid/{result.identifiers[0].value}.jpg",
            )
            for result in (blade_runner(), breaking_bad())
            if result.kind is request.kind and term in result.title.casefold()
        ]
        return tuple(found[: request.limit])

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        for result in (blade_runner(), breaking_bad()):
            if request.kind is result.kind and request.identifier in result.identifiers:
                return result
        return None


definition = MetadataProviderDefinition(
    PluginManifest(
        "test.controlled-metadata",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "search", "movie", "series", "tmdb", "tvdb"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    ControlledMetadataProvider,
)
