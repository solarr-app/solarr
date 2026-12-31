"""Built-in keyless Audible catalog provider and multi-region lookup fallback."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import ClassVar
from urllib.parse import parse_qs, urlsplit

import pytest

from solarr.builtins._audible import AudibleMetadataProvider, _rating
from solarr.builtins.audible import definition
from solarr.host import WriteCoordinator
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.metadata import MetadataProviderService
from solarr.plugins.registry import discover_metadata_providers
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    MetadataAlternateTitle,
    MetadataCollection,
    MetadataCredit,
    MetadataIdentifier,
    MetadataImage,
    MetadataKind,
    MetadataLookup,
    MetadataQuery,
    MetadataRating,
)

from .conftest import QuietHandler, entry_point, serve


class _AudibleHandler(QuietHandler):
    routes: ClassVar[dict[str, tuple[int, dict[str, object]]]] = {}
    paths: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        type(self).paths.append(self.path)
        parsed = urlsplit(self.path)
        status, body = type(self).routes.get(parsed.path, (404, {"error": "not found"}))
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class _DeHandler(_AudibleHandler):
    routes: ClassVar[dict[str, tuple[int, dict[str, object]]]] = {}
    paths: ClassVar[list[str]] = []


@pytest.fixture
def server_url() -> Iterator[str]:
    _AudibleHandler.routes = {}
    _AudibleHandler.paths = []
    with serve(_AudibleHandler) as url:
        yield url


def test_audible_manifest_declares_capabilities_and_region_choices() -> None:
    manifest = definition.manifest
    assert manifest.plugin_id == "org.solarr.audible"
    assert manifest.kind == METADATA_PROVIDER_KIND
    assert manifest.capabilities == frozenset(
        {
            "probe",
            "lookup",
            "search",
            "audiobook",
            "audible",
            "browse:audiobook",
            "explore:audiobook",
            "recommendations:audiobook",
            "person:audible",
        }
    )
    fields = {field.name: field for field in manifest.configuration}
    assert fields["region"].default == "com"
    assert [choice.value for choice in fields["region"].choices] == [
        "com",
        "co.uk",
        "ca",
        "com.au",
        "de",
        "fr",
        "it",
        "es",
        "co.jp",
        "in",
        "com.br",
    ]
    assert fields["base_url"].required is False
    assert fields["base_url"].default is None
    assert fields["timeout"].default == "10"
    assert all(field.label for field in manifest.configuration)


def test_audible_search_maps_candidates_and_skips_podcasts(server_url: str) -> None:
    _AudibleHandler.routes["/1.0/catalog/products"] = (
        200,
        {
            "products": [
                {
                    "asin": "B00PODCAST",
                    "title": "Some Podcast",
                    "content_delivery_type": "PodcastParent",
                    "content_type": "Show",
                },
                {
                    "asin": "B08G9PRS1K",
                    "title": "Project Hail Mary",
                    "content_delivery_type": "SinglePartBook",
                    "content_type": "Product",
                    "release_date": "2021-05-04",
                    "publisher_summary": "<p>Ryland Grace &amp; friends</p>",
                    "product_images": {
                        "500": "https://img.example/500.jpg",
                        "1024": "https://img.example/1024.jpg",
                    },
                    "authors": [{"asin": "A1", "name": "Andy Weir"}],
                    "narrators": [{"name": "Ray Porter"}],
                    "format_type": "unabridged",
                },
                {
                    "asin": "B00EPISODE",
                    "title": "Episode 1",
                    "content_delivery_type": "PodcastEpisode",
                    "content_type": "Episode",
                },
                {
                    "asin": "B000000002",
                    "title": "Shortened Tale",
                    "content_delivery_type": "SinglePartBook",
                    "contributors": [
                        {"name": "Jane Doe", "role": "Author"},
                        {"name": "John Smith", "role": "Narrator"},
                    ],
                    "format_type": "abridged",
                },
            ]
        },
    )
    provider = AudibleMetadataProvider({"region": "com", "base_url": server_url})

    hits = provider.search(MetadataQuery(MetadataKind.AUDIOBOOK, "hail mary", limit=5))

    assert len(hits) == 2
    first, second = hits
    assert first.kind is MetadataKind.AUDIOBOOK
    assert first.identifier == MetadataIdentifier("audible", "com:B08G9PRS1K")
    assert first.title == "Project Hail Mary"
    assert first.year == 2021
    assert first.overview == "Ryland Grace & friends"
    assert first.poster_url == "https://img.example/1024.jpg"
    assert first.authors == ("Andy Weir",)
    assert first.narrators == ("Ray Porter",)
    assert first.abridged is False

    assert second.identifier == MetadataIdentifier("audible", "com:B000000002")
    assert second.authors == ("Jane Doe",)
    assert second.narrators == ("John Smith",)
    assert second.abridged is True

    query = parse_qs(urlsplit(_AudibleHandler.paths[0]).query)
    assert query["keywords"] == ["hail mary"]

    assert provider.search(MetadataQuery(MetadataKind.AUDIOBOOK, "hail mary", limit=1)) == (first,)
    assert provider.search(MetadataQuery(MetadataKind.MOVIE, "hail mary")) == ()
    assert provider.search(MetadataQuery(MetadataKind.SERIES, "hail mary")) == ()

    _AudibleHandler.routes.clear()
    assert provider.search(MetadataQuery(MetadataKind.AUDIOBOOK, "missing")) == ()


def test_audible_lookup_maps_full_recording_metadata(server_url: str) -> None:
    _AudibleHandler.routes["/1.0/catalog/products/B08G9PRS1K"] = (
        200,
        {
            "product": {
                "asin": "B08G9PRS1K",
                "title": "Project Hail Mary",
                "subtitle": "A Novel",
                "language": "english",
                "release_date": "2021-05-04",
                "publisher_summary": "<p>Alone in <b>space</b> &amp; time.</p>",
                "runtime_length_min": 970,
                "publisher_name": "Audible Studios",
                "format_type": "unabridged",
                "content_delivery_type": "SinglePartBook",
                "product_images": {
                    "500": "https://img.example/500.jpg",
                    "2400": "https://img.example/2400.jpg",
                    "1024": "https://img.example/1024.jpg",
                },
                "rating": {
                    "overall_distribution": {
                        "average_rating": 4.85,
                        "num_ratings": 12345,
                    }
                },
                "series": [
                    {
                        "asin": "B00SERIES1",
                        "title": "Space Stories",
                        "sequence": "1",
                    }
                ],
                "authors": [{"asin": "A1", "name": "Andy Weir"}],
                "narrators": [{"name": "Ray Porter"}],
                "contributors": [
                    {"name": "Andy Weir", "role": "Author"},
                    {"name": "Max Editor", "role": "Editor"},
                ],
                "category_ladders": [
                    {
                        "ladder": [
                            {"id": "1", "name": "Science Fiction"},
                            {"id": "2", "name": "Space Opera"},
                        ]
                    },
                    {
                        "ladder": [
                            {"id": "3", "name": "Science Fiction"},
                            {"id": "4", "name": "Hard Sci-Fi"},
                        ]
                    },
                ],
            }
        },
    )
    provider = AudibleMetadataProvider({"region": "com", "base_url": server_url})

    prefixed = provider.lookup(
        MetadataLookup(MetadataKind.AUDIOBOOK, MetadataIdentifier("audible", "com:B08G9PRS1K"))
    )
    bare = provider.lookup(
        MetadataLookup(MetadataKind.AUDIOBOOK, MetadataIdentifier("audible", "B08G9PRS1K"))
    )

    assert prefixed is not None
    assert bare == prefixed
    assert prefixed.kind is MetadataKind.AUDIOBOOK
    assert prefixed.title == "Project Hail Mary"
    assert prefixed.alternate_titles == (
        MetadataAlternateTitle("Project Hail Mary: A Novel", "audible"),
    )
    assert prefixed.identifiers == (MetadataIdentifier("audible", "com:B08G9PRS1K"),)
    assert prefixed.original_language == "english"
    assert prefixed.year == 2021
    assert prefixed.release_date == date(2021, 5, 4)
    assert prefixed.overview == "Alone in space & time."
    assert prefixed.runtime_minutes == 970
    assert prefixed.publisher == "Audible Studios"
    assert prefixed.abridged is False
    assert prefixed.images == (MetadataImage("poster", "https://img.example/2400.jpg"),)
    assert prefixed.ratings == (MetadataRating("audible", 9.7, 12345),)
    assert prefixed.collection == MetadataCollection(
        "Space Stories",
        MetadataIdentifier("audible", "com:B00SERIES1"),
        position="1",
    )
    assert prefixed.credits == (
        MetadataCredit("author", "Andy Weir"),
        MetadataCredit("narrator", "Ray Porter"),
        MetadataCredit("editor", "Max Editor"),
    )
    assert prefixed.genres == ("Science Fiction", "Space Opera", "Hard Sci-Fi")


def test_audible_lookup_respects_region_prefix_and_ignores_non_audiobook_kinds(
    server_url: str,
) -> None:
    _AudibleHandler.routes["/1.0/catalog/products/B00PODCAST"] = (
        200,
        {
            "product": {
                "asin": "B00PODCAST",
                "title": "Podcast Show",
                "content_delivery_type": "PodcastParent",
            }
        },
    )
    provider = AudibleMetadataProvider({"region": "com", "base_url": server_url})

    assert (
        provider.lookup(
            MetadataLookup(MetadataKind.AUDIOBOOK, MetadataIdentifier("audible", "de:B00DE12345"))
        )
        is None
    )
    assert (
        provider.lookup(MetadataLookup(MetadataKind.AUDIOBOOK, MetadataIdentifier("tmdb", "123")))
        is None
    )
    assert (
        provider.lookup(
            MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("audible", "com:B08G9PRS1K"))
        )
        is None
    )
    assert (
        provider.lookup(
            MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("audible", "com:B08G9PRS1K"))
        )
        is None
    )
    assert _AudibleHandler.paths == []

    assert (
        provider.lookup(
            MetadataLookup(MetadataKind.AUDIOBOOK, MetadataIdentifier("audible", "com:B00MISSING"))
        )
        is None
    )
    assert (
        provider.lookup(
            MetadataLookup(MetadataKind.AUDIOBOOK, MetadataIdentifier("audible", "com:B00PODCAST"))
        )
        is None
    )


@pytest.mark.parametrize(
    "overall",
    [
        {"average_rating": float("nan"), "num_ratings": 10},
        {"average_rating": float("inf"), "num_ratings": 10},
        {"average_rating": float("-inf"), "num_ratings": 10},
        {"display_average_rating": "NaN", "num_ratings": 10},
        {"display_average_rating": "inf", "num_ratings": 10},
    ],
)
def test_audible_rating_ignores_non_finite_scores(overall: dict[str, object]) -> None:
    assert _rating({"overall_distribution": overall}) is None


def test_audible_probe_reports_reachability(server_url: str) -> None:
    provider = AudibleMetadataProvider({"region": "com", "base_url": server_url})

    _AudibleHandler.routes["/1.0/catalog/products"] = (200, {"products": []})
    ok = provider.probe()
    assert ok.ok is True
    assert ok.message == "Audible responded"

    _AudibleHandler.routes["/1.0/catalog/products"] = (503, {"error": "unavailable"})
    failed = provider.probe()
    assert failed.ok is False
    assert failed.message == "Audible probe failed"


def test_audible_rejects_invalid_region_and_bad_base_url() -> None:
    with pytest.raises(ValueError, match="region"):
        AudibleMetadataProvider({"region": "mars"})

    with pytest.raises(ValueError, match="http or https URL"):
        AudibleMetadataProvider({"base_url": "ftp://api.audible.com"})

    with pytest.raises(ValueError, match="http or https URL"):
        AudibleMetadataProvider({"base_url": "api.audible.com"})

    with pytest.raises(ValueError, match="http or https URL"):
        AudibleMetadataProvider({"base_url": ""})


def test_resolve_with_provider_falls_through_to_matching_region_instance(
    tmp_path: Path,
) -> None:
    _AudibleHandler.routes = {}
    _AudibleHandler.paths = []
    _DeHandler.routes = {
        "/1.0/catalog/products/B00DE12345": (
            200,
            {
                "product": {
                    "asin": "B00DE12345",
                    "title": "Der Marsianer",
                    "language": "german",
                    "content_delivery_type": "SinglePartBook",
                }
            },
        )
    }
    _DeHandler.paths = []

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    registry = discover_metadata_providers(
        (entry_point("audible", "solarr.builtins.audible:definition", "solarr.metadata_providers"),)
    )
    service = MetadataProviderService(
        registry,
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    try:
        with serve(_AudibleHandler) as com_url, serve(_DeHandler) as de_url:
            service.add(
                PluginInstance(
                    None,
                    "audible-com",
                    "Audible US",
                    "org.solarr.audible",
                    1,
                    {"region": "com", "base_url": com_url},
                )
            )
            service.add(
                PluginInstance(
                    None,
                    "audible-de",
                    "Audible DE",
                    "org.solarr.audible",
                    1,
                    {"region": "de", "base_url": de_url},
                )
            )

            key, result = service.resolve_with_provider(
                MetadataLookup(
                    MetadataKind.AUDIOBOOK,
                    MetadataIdentifier("audible", "de:B00DE12345"),
                )
            )

            assert key == "audible-de"
            assert result is not None
            assert result.title == "Der Marsianer"
            assert result.identifiers == (MetadataIdentifier("audible", "de:B00DE12345"),)
            assert _AudibleHandler.paths == []
            assert len(_DeHandler.paths) == 1

            missing_key, missing = service.resolve_with_provider(
                MetadataLookup(
                    MetadataKind.AUDIOBOOK,
                    MetadataIdentifier("audible", "fr:B00FR12345"),
                )
            )
            assert (missing_key, missing) == ("audible-com", None)
    finally:
        service.shutdown()
        engine.dispose()


def test_audible_answers_nothing_for_a_product_without_a_title(server_url: str) -> None:
    # What Audible answers, with 200, for an ASIN it does not know in a region.
    _AudibleHandler.routes["/1.0/catalog/products/B00UNKNOWN"] = (
        200,
        {"product": {"asin": "B00UNKNOWN"}, "response_groups": ["always-returned"]},
    )
    provider = AudibleMetadataProvider({"region": "com", "base_url": server_url})

    assert (
        provider.lookup(
            MetadataLookup(MetadataKind.AUDIOBOOK, MetadataIdentifier("audible", "B00UNKNOWN"))
        )
        is None
    )


def test_a_region_without_the_title_falls_through_to_the_next(tmp_path: Path) -> None:
    _AudibleHandler.routes = {
        "/1.0/catalog/products/B00DE12345": (200, {"product": {"asin": "B00DE12345"}})
    }
    _AudibleHandler.paths = []
    _DeHandler.routes = {
        "/1.0/catalog/products/B00DE12345": (
            200,
            {"product": {"asin": "B00DE12345", "title": "Der Marsianer"}},
        )
    }
    _DeHandler.paths = []
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    service = MetadataProviderService(
        discover_metadata_providers(
            (
                entry_point(
                    "audible", "solarr.builtins.audible:definition", "solarr.metadata_providers"
                ),
            )
        ),
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    try:
        with serve(_AudibleHandler) as com_url, serve(_DeHandler) as de_url:
            for region, url in (("com", com_url), ("de", de_url)):
                service.add(
                    PluginInstance(
                        None,
                        f"audible-{region}",
                        f"Audible {region}",
                        "org.solarr.audible",
                        1,
                        {"region": region, "base_url": url},
                    )
                )

            # A bare ASIN names no region, so each is asked in turn.
            key, result = service.resolve_with_provider(
                MetadataLookup(MetadataKind.AUDIOBOOK, MetadataIdentifier("audible", "B00DE12345"))
            )

            assert key == "audible-de"
            assert result is not None
            assert result.title == "Der Marsianer"
            assert len(_AudibleHandler.paths) == 1
    finally:
        service.shutdown()
        engine.dispose()
