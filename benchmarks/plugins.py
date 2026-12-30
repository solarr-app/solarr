"""The plugins a benchmark host runs: a synthetic catalog, an indexer, a client.

The metadata provider answers any numeric ``tmdb`` movie or ``tvdb`` series
identifier with a deterministic title, so a library of any size can be added
through the same lookup-and-add path the web UI takes. The indexer and download
client are the test suite's controlled fakes: every query has one correct
release and one decoy, and a grab writes real bytes that an import moves.
Nothing here opens a socket, so a timing measures the host, not a network.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from importlib.metadata import EntryPoint

from tests.fake_pipeline_plugins import PipelineIndexer, indexer_definition

from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.registry import (
    HostPlugins,
    discover_download_clients,
    discover_indexers,
    discover_media_servers,
    discover_metadata_providers,
)
from solarr_plugin_api import (
    MEDIA_SERVER_KIND,
    METADATA_PROVIDER_KIND,
    ActivityItem,
    ActivitySnapshot,
    ActivityTarget,
    ConfigField,
    EpisodeMetadata,
    FeedRequest,
    IndexerDefinition,
    MediaServerDefinition,
    MetadataCandidate,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataResult,
    PluginManifest,
    ProbeResult,
    Release,
)

#: Deterministic and boring on purpose, like the scale seed's: the titles are
#: only there to be sorted, searched and paged.
WORDS = (
    "Aurora",
    "Basalt",
    "Cinder",
    "Delta",
    "Ember",
    "Fathom",
    "Granite",
    "Harbour",
    "Isotope",
    "Junction",
)

SEASONS = 2
EPISODES_PER_SEASON = 8

#: Episode air dates are spread around this day so the calendar has a window
#: to fill. Fixed rather than today, so two runs seed the same library.
EPOCH = date(2026, 1, 5)


def movie_title(index: int) -> str:
    return f"{WORDS[index % len(WORDS)]} {index:05d}"


def series_title(index: int) -> str:
    return f"{WORDS[index % len(WORDS)]} Chronicles {index:05d}"


def movie(index: int) -> MetadataResult:
    return MetadataResult(
        MetadataKind.MOVIE,
        movie_title(index),
        (MetadataIdentifier("tmdb", identifier(index)),),
        year=1970 + index % 55,
        overview=f"Synthetic movie number {index}.",
        runtime_minutes=90 + index % 60,
        genres=("Drama",) if index % 2 else ("Comedy",),
        theatrical_release=EPOCH - timedelta(days=index % 900),
    )


def series(index: int) -> MetadataResult:
    first = EPOCH + timedelta(days=index % 200 - 100)
    return MetadataResult(
        MetadataKind.SERIES,
        series_title(index),
        (MetadataIdentifier("tvdb", identifier(index)),),
        year=1990 + index % 35,
        overview=f"Synthetic series number {index}.",
        status="continuing" if index % 3 else "ended",
        network="Synthetic",
        episodes=tuple(
            EpisodeMetadata(
                MetadataIdentifier("tvdb", f"{index}-{season}-{number}"),
                season,
                number,
                f"Episode {number}",
                air_date=first + timedelta(weeks=(season - 1) * EPISODES_PER_SEASON + number),
            )
            for season in range(1, SEASONS + 1)
            for number in range(1, EPISODES_PER_SEASON + 1)
        ),
    )


def identifier(index: int) -> str:
    """Provider identifiers are positive, so index 0 is identifier 1."""

    return str(index + 1)


def _lookup(kind: MetadataKind, value: str) -> MetadataResult | None:
    if not value.isdigit() or int(value) < 1:
        return None
    index = int(value) - 1
    return movie(index) if kind is MetadataKind.MOVIE else series(index)


class SyntheticMetadataProvider:
    """Any numeric identifier is a title; a search for a title's name finds it."""

    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "synthetic catalog available")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        # A search names one title by its trailing number, as a person types
        # the title they mean; the provider answers it and its neighbours.
        number = request.term.rsplit(" ", 1)[-1]
        if not number.isdigit():
            return ()
        found: list[MetadataCandidate] = []
        for index in range(int(number), int(number) + request.limit):
            result = _lookup(request.kind, identifier(index))
            if result is not None:
                found.append(
                    MetadataCandidate(
                        result.kind,
                        result.identifiers[0],
                        result.title,
                        year=result.year,
                        overview=result.overview,
                    )
                )
        return tuple(found)

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        expected = "tmdb" if request.kind is MetadataKind.MOVIE else "tvdb"
        if request.identifier.namespace != expected:
            return None
        return _lookup(request.kind, request.identifier.value)


definition = MetadataProviderDefinition(
    PluginManifest(
        "bench.synthetic-metadata",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "search", "movie", "series", "tmdb", "tvdb"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    SyntheticMetadataProvider,
)


#: Releases each RSS pass reads: library movies at a quality the profile
#: refuses, so every pass judges what it reads and grabs nothing, as most of a
#: household's passes do.
FEED_SIZE = 100


class FeedIndexer(PipelineIndexer):
    """The controlled indexer, with a recent feed for RSS sync."""

    def recent(self, request: FeedRequest, timeout: float) -> tuple[Release, ...]:
        del timeout
        return tuple(
            Release(
                f"{movie_title(index).replace(' ', '.')}.{movie(index).year}.720p.HDTV.x264-FEED",
                f"http://controlled.invalid/feed/{index}.torrent",
                size=1_500_000_000,
                seeders=10,
                protocol="torrent",
            )
            for index in range(min(request.limit, FEED_SIZE))
        )


feed_indexer_definition = IndexerDefinition(
    replace(
        indexer_definition.manifest,
        capabilities=indexer_definition.manifest.capabilities | {"rss"},
    ),
    FeedIndexer,
)


class SyntheticMediaServer:
    """Every seeded title, added 90 days ago and never watched by its one account.

    ``movies`` and ``series`` say how many the library holds; the flow that
    registers the server states them.
    """

    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._movies = int(configuration["movies"])
        self._series = int(configuration["series"])

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "synthetic media server ready")

    def snapshot(self) -> ActivitySnapshot:
        now = datetime.now(UTC)
        added = now - timedelta(days=90)
        movies = (
            ActivityTarget(
                f"movie-{index}",
                "movie",
                (MetadataIdentifier("tmdb", identifier(index)),),
                (ActivityItem(f"movie-{index}", (), False, added),),
                False,
                added,
            )
            for index in range(self._movies)
        )
        series = (
            ActivityTarget(
                f"series-{index}",
                "series",
                (MetadataIdentifier("tvdb", identifier(index)),),
                tuple(
                    ActivityItem(
                        f"series-{index}-{season}-{number}", (season, number), False, added
                    )
                    for season in range(1, SEASONS + 1)
                    for number in range(1, EPISODES_PER_SEASON + 1)
                ),
                False,
                added,
            )
            for index in range(self._series)
        )
        return ActivitySnapshot(now, ("bench-account",), (*movies, *series))


media_server_definition = MediaServerDefinition(
    PluginManifest(
        "bench.synthetic-media-server",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "activity", "movie", "series"}),
        (ConfigField("movies"), ConfigField("series")),
        kind=MEDIA_SERVER_KIND,
    ),
    SyntheticMediaServer,
)


def _entry_point(name: str, value: str) -> EntryPoint:
    return EntryPoint(name=name, value=value, group="benchmarks")


def bench_plugins() -> HostPlugins:
    """The synthetic catalog and media server, the test suite's controlled
    download client, and its controlled indexer with a feed."""

    return HostPlugins(
        indexers=discover_indexers(
            (_entry_point("pipeline", "benchmarks.plugins:feed_indexer_definition"),)
        ),
        download_clients=discover_download_clients(
            (
                _entry_point(
                    "pipeline-client", "tests.fake_pipeline_plugins:download_client_definition"
                ),
            )
        ),
        metadata_providers=discover_metadata_providers(
            (_entry_point("synthetic-metadata", "benchmarks.plugins:definition"),)
        ),
        media_servers=discover_media_servers(
            (_entry_point("synthetic-media-server", "benchmarks.plugins:media_server_definition"),)
        ),
        channel=InProcessPluginChannel(),
    )
