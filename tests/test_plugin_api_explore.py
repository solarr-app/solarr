"""Plugin API contract, codecs, runtime fallbacks, and service routing for explore/person."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

import pytest

import solarr_plugin_api
from solarr.host import WriteCoordinator
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.metadata import AnswerCache, MetadataProviderService, UnservedNamespace
from solarr.plugins.registry import ActivationError, discover_metadata_providers
from solarr.plugins.results import decode_result, encode_result
from solarr.plugins.runtime import AdapterRuntime
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    ConfigField,
    MetadataCandidate,
    MetadataCastMember,
    MetadataCollectionDetail,
    MetadataCrewMember,
    MetadataExploreQuery,
    MetadataExternalLink,
    MetadataIdentifier,
    MetadataKind,
    MetadataPerson,
    MetadataPersonCredit,
    MetadataPersonLookup,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataResult,
    MetadataTitleExplore,
    PersonMetadataProvider,
    PluginManifest,
    ProbeResult,
    TitleExploreProvider,
)
from solarr_plugin_api.metadata_provider import MetadataLookup

from .conftest import entry_point


def test_explore_and_person_exports_and_validation() -> None:
    expected = {
        "MetadataCastMember",
        "MetadataCollectionDetail",
        "MetadataCrewMember",
        "MetadataExploreQuery",
        "MetadataExternalLink",
        "MetadataPerson",
        "MetadataPersonCredit",
        "MetadataPersonLookup",
        "MetadataTitleExplore",
        "PersonMetadataProvider",
        "TitleExploreProvider",
    }
    assert expected <= set(solarr_plugin_api.__all__)

    person_id = MetadataIdentifier("tmdb", "501")
    movie_id = MetadataIdentifier("tmdb", "603")

    with pytest.raises(ValueError, match="kind"):
        MetadataExternalLink("   ", "https://example.com")
    with pytest.raises(ValueError, match="URL"):
        MetadataExternalLink("imdb", "  ")
    with pytest.raises(ValueError, match="at least one identifier"):
        MetadataExploreQuery(MetadataKind.MOVIE, ())
    with pytest.raises(ValueError, match="unique"):
        MetadataExploreQuery(MetadataKind.MOVIE, (movie_id, movie_id))
    with pytest.raises(ValueError, match="name"):
        MetadataCastMember(person_id, " ")
    with pytest.raises(ValueError, match="episode count"):
        MetadataCastMember(person_id, "Actor", episode_count=-1)
    with pytest.raises(ValueError, match="role"):
        MetadataCrewMember(person_id, "Director Name", " ")
    with pytest.raises(ValueError, match="title"):
        MetadataCollectionDetail(" ", movie_id)
    with pytest.raises(ValueError, match="budget"):
        MetadataTitleExplore(budget=-10)
    with pytest.raises(ValueError, match="revenue"):
        MetadataTitleExplore(revenue=-10)
    with pytest.raises(ValueError, match="ISO 3166-1 alpha-2"):
        MetadataTitleExplore(original_country="usa")
    with pytest.raises(ValueError, match="popularity"):
        MetadataPersonCredit(
            MetadataCandidate(MetadataKind.MOVIE, movie_id, "Film"),
            "cast",
            popularity=-0.1,
        )
    with pytest.raises(ValueError, match="name"):
        MetadataPerson(person_id, " ")


def test_explore_and_person_protocols_and_codecs() -> None:
    class _Plain:
        pass

    class _ExploreAndPerson:
        def explore_title(self, request: MetadataExploreQuery) -> MetadataTitleExplore | None:
            del request
            return None

        def lookup_person(self, request: MetadataPersonLookup) -> MetadataPerson | None:
            del request
            return None

    assert not isinstance(_Plain(), TitleExploreProvider)
    assert not isinstance(_Plain(), PersonMetadataProvider)
    assert isinstance(_ExploreAndPerson(), TitleExploreProvider)
    assert isinstance(_ExploreAndPerson(), PersonMetadataProvider)

    runtime = AdapterRuntime(_Plain(), METADATA_PROVIDER_KIND)
    explore_query = MetadataExploreQuery(MetadataKind.MOVIE, (MetadataIdentifier("tmdb", "1"),))
    person_query = MetadataPersonLookup(MetadataIdentifier("tmdb", "2"))
    assert runtime.invoke("explore_title", (explore_query,), {}, 5.0) is None
    assert runtime.invoke("lookup_person", (person_query,), {}, 5.0) is None

    candidate = MetadataCandidate(
        MetadataKind.MOVIE, MetadataIdentifier("tmdb", "603"), "The Matrix", year=1999, rating=8.2
    )
    explore = MetadataTitleExplore(
        cast=(
            MetadataCastMember(
                MetadataIdentifier("tmdb", "6384"),
                "Keanu Reeves",
                character="Neo",
                image_url="https://image.tmdb.org/t/p/w185/neo.jpg",
                episode_count=None,
            ),
        ),
        crew=(
            MetadataCrewMember(
                MetadataIdentifier("tmdb", "9340"), "Lana Wachowski", role="Director"
            ),
        ),
        collection=MetadataCollectionDetail(
            "The Matrix Collection",
            MetadataIdentifier("tmdb", "2344"),
            overview="Virtual reality saga.",
            items=(candidate,),
        ),
        recommendations=(candidate,),
        similar=(),
        tagline="Welcome to the Real World.",
        budget=63000000,
        revenue=463517383,
        external_links=(MetadataExternalLink("imdb", "https://www.imdb.com/title/tt0133093/"),),
        original_title="The Matrix",
        original_language="en",
        original_country="US",
    )
    encoded_explore = encode_result("metadata provider", "explore_title", explore)
    assert decode_result("metadata provider", "explore_title", encoded_explore) == explore
    assert (
        decode_result(
            "metadata provider",
            "explore_title",
            encode_result("metadata provider", "explore_title", None),
        )
        is None
    )

    person = MetadataPerson(
        identifier=MetadataIdentifier("tmdb", "6384"),
        name="Keanu Reeves",
        biography="Canadian actor.",
        known_for="Acting",
        birthday=date(1964, 9, 2),
        place_of_birth="Beirut, Lebanon",
        image_url="https://image.tmdb.org/t/p/w342/keanu.jpg",
        external_links=(MetadataExternalLink("imdb", "https://www.imdb.com/name/nm0000206/"),),
        credits=(MetadataPersonCredit(candidate, "cast", role="Neo", popularity=42.5),),
    )
    encoded_person = encode_result("metadata provider", "lookup_person", person)
    assert decode_result("metadata provider", "lookup_person", encoded_person) == person
    assert (
        decode_result(
            "metadata provider",
            "lookup_person",
            encode_result("metadata provider", "lookup_person", None),
        )
        is None
    )


class _StubState:
    def __init__(self) -> None:
        self.explore_calls: list[str] = []
        self.person_calls: list[str] = []
        self.explore_answers: dict[str, MetadataTitleExplore | None] = {}
        self.person_answers: dict[str, MetadataPerson | None] = {}
        self.failures: set[str] = set()

    def reset(self) -> None:
        self.explore_calls.clear()
        self.person_calls.clear()
        self.explore_answers.clear()
        self.person_answers.clear()
        self.failures.clear()


_STATE = _StubState()


class _StubProvider:
    def __init__(self, config: Mapping[str, str]) -> None:
        self._name = config["name"]

    def probe(self) -> ProbeResult:
        return ProbeResult(True, self._name)

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        return ()

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        del request
        return None

    def explore_title(self, request: MetadataExploreQuery) -> MetadataTitleExplore | None:
        del request
        _STATE.explore_calls.append(self._name)
        if self._name in _STATE.failures:
            raise RuntimeError(f"{self._name} failed")
        return _STATE.explore_answers.get(self._name)

    def lookup_person(self, request: MetadataPersonLookup) -> MetadataPerson | None:
        del request
        _STATE.person_calls.append(self._name)
        if self._name in _STATE.failures:
            raise RuntimeError(f"{self._name} failed")
        return _STATE.person_answers.get(self._name)


cast_only_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.cast_only",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "series", "explore:series", "person:tvdb"}),
        (ConfigField("name", True),),
        kind=METADATA_PROVIDER_KIND,
    ),
    _StubProvider,
)
recs_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.recs",
        1,
        "1.0.0",
        1,
        frozenset(
            {
                "probe",
                "lookup",
                "movie",
                "explore:movie",
                "explore:series",
                "recommendations:movie",
                "recommendations:series",
                "person:tmdb",
            }
        ),
        (ConfigField("name", True),),
        kind=METADATA_PROVIDER_KIND,
    ),
    _StubProvider,
)
audio_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.audio",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup", "audiobook", "explore:audiobook", "person:audible"}),
        (ConfigField("name", True),),
        kind=METADATA_PROVIDER_KIND,
    ),
    _StubProvider,
)


def _service(tmp_path: Path) -> MetadataProviderService:
    _STATE.reset()
    database = tmp_path / "metadata.db"
    migrate(database)
    engine = create_library_engine(database)
    registry = discover_metadata_providers(
        (
            entry_point(
                "cast-only", f"{__name__}:cast_only_definition", "solarr.metadata_providers"
            ),
            entry_point("recs", f"{__name__}:recs_definition", "solarr.metadata_providers"),
            entry_point("audio", f"{__name__}:audio_definition", "solarr.metadata_providers"),
        )
    )
    return MetadataProviderService(
        registry,
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )


def test_explore_prefers_recommendations_provider_and_falls_back_on_failure(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.add(
        PluginInstance(
            None,
            "cast-first",
            "Cast First",
            "test.cast_only",
            1,
            {"name": "cast-first"},
            enabled=True,
        )
    )
    service.add(
        PluginInstance(
            None,
            "recs-second",
            "Recs Second",
            "test.recs",
            1,
            {"name": "recs-second"},
            enabled=True,
        )
    )
    cache = AnswerCache(lifetime=60.0)
    recs_answer = MetadataTitleExplore(tagline="With recs")
    cast_answer = MetadataTitleExplore(tagline="Cast only")
    _STATE.explore_answers = {"recs-second": recs_answer, "cast-first": cast_answer}

    query = MetadataExploreQuery(MetadataKind.SERIES, (MetadataIdentifier("tvdb", "81189"),))
    assert service.explore_title(query, answers=cache) == recs_answer
    assert _STATE.explore_calls == ["recs-second"]

    # If the recommendations provider fails, the healthy explore provider answers.
    _STATE.reset()
    _STATE.explore_answers = {"recs-second": recs_answer, "cast-first": cast_answer}
    _STATE.failures = {"recs-second"}
    assert service.explore_title(query, answers=AnswerCache(lifetime=60.0)) == cast_answer
    assert _STATE.explore_calls == ["recs-second", "cast-first"]

    # When all tried providers fail, ActivationError surfaces.
    _STATE.reset()
    _STATE.failures = {"recs-second", "cast-first"}
    with pytest.raises(ActivationError):
        service.explore_title(query, answers=AnswerCache(lifetime=60.0))


def test_lookup_person_restricts_providers_to_allowed_kinds(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.add(
        PluginInstance(
            None, "tvdb-src", "TVDB", "test.cast_only", 1, {"name": "tvdb-src"}, enabled=True
        )
    )
    service.add(
        PluginInstance(None, "tmdb-src", "TMDB", "test.recs", 1, {"name": "tmdb-src"}, enabled=True)
    )
    service.add(
        PluginInstance(
            None, "audible-src", "Audible", "test.audio", 1, {"name": "audible-src"}, enabled=True
        )
    )

    assert service.has_person_source("tmdb", ("movie",)) is True
    assert service.has_person_source("tvdb", ("movie",)) is False
    assert service.has_person_source("audible", ("movie", "series")) is False
    assert service.has_person_source("audible", ("audiobook",)) is True
    assert service.has_person_source("tmdb", ()) is False

    # Disallowed media kind fails with UnservedNamespace and calls no provider.
    with pytest.raises(UnservedNamespace):
        service.lookup_person(
            MetadataPersonLookup(MetadataIdentifier("tvdb", "123")),
            allowed_kinds=("movie",),
        )
    with pytest.raises(UnservedNamespace):
        service.lookup_person(
            MetadataPersonLookup(MetadataIdentifier("audible", "com:author:Ada")),
            allowed_kinds=("movie", "series"),
        )
    assert _STATE.person_calls == []

    # Allowed kind resolves and caches cleanly.
    expected = MetadataPerson(MetadataIdentifier("tmdb", "501"), "Actor")
    _STATE.person_answers["tmdb-src"] = expected
    cache = AnswerCache(lifetime=60.0)
    assert (
        service.lookup_person(
            MetadataPersonLookup(MetadataIdentifier("tmdb", "501")),
            allowed_kinds=("movie",),
            answers=cache,
        )
        == expected
    )
    assert _STATE.person_calls == ["tmdb-src"]
    assert (
        service.lookup_person(
            MetadataPersonLookup(MetadataIdentifier("tmdb", "501")),
            allowed_kinds=("movie",),
            answers=cache,
        )
        == expected
    )
    assert _STATE.person_calls == ["tmdb-src"]
