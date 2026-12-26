from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from datetime import date
from pathlib import Path
from typing import ClassVar

import pytest

from solarr.builtins._tmdb import TmdbRefused
from solarr.builtins._tvdb import TvdbRefused
from solarr.host import WriteCoordinator
from solarr.media.movie import MinimumAvailability, movie_available
from solarr.metadata import MetadataProviderService
from solarr.plugin_channel import InProcessPluginChannel
from solarr.plugins import ActivationError, ConfigurationError, discover_metadata_providers
from solarr.storage import PluginInstance, PluginInstanceStore, create_library_engine, migrate
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    ConfigField,
    MetadataCandidate,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataProvider,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataResult,
    PluginManifest,
    ProbeResult,
)

from .conftest import QuietHandler, entry_point, serve


def _registry():
    return discover_metadata_providers(
        (
            entry_point("tmdb", "solarr.builtins.tmdb:definition", "solarr.metadata_providers"),
            entry_point("tvdb", "solarr.builtins.tvdb:definition", "solarr.metadata_providers"),
            entry_point("tvmaze", "solarr.builtins.tvmaze:definition", "solarr.metadata_providers"),
        )
    )


class _FailingProvider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._secret = configuration["token"]

    def probe(self) -> ProbeResult:
        raise RuntimeError(self._secret)

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        del request
        raise RuntimeError(self._secret)

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        raise RuntimeError(self._secret)


def _failing_factory(configuration: Mapping[str, str]) -> MetadataProvider:
    return _FailingProvider(configuration)


failing_definition = MetadataProviderDefinition(
    PluginManifest(
        "example.failing.metadata",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "lookup"}),
        (ConfigField("token", secret=True),),
        kind=METADATA_PROVIDER_KIND,
    ),
    _failing_factory,
)


class _TmdbHandler(QuietHandler):
    authorization = ""
    requested_path = ""
    status = 200

    def do_GET(self) -> None:
        type(self).authorization = self.headers.get("Authorization") or ""
        type(self).requested_path = self.path
        if self.status != 200:
            self.send_response(self.status)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path.startswith("/3/authentication"):
            self._json({"success": True})
        elif self.path.startswith("/3/search/movie"):
            self._json(
                {
                    "results": [
                        {
                            "id": 603,
                            "title": "The Matrix",
                            "original_title": "The Matrix",
                            "release_date": "1999-03-30",
                            "overview": "A hacker learns the truth.",
                            "poster_path": "/poster.jpg",
                        },
                        {"id": 604, "title": ""},
                    ]
                }
            )
        elif self.path.startswith("/3/movie/118301"):
            # Shaped like TMDB's Inazuma Eleven film: no US
            # entry, the first country lists only a TV airing, and the
            # theatrical and digital dates are other countries'.
            self._json(
                {
                    "id": 118301,
                    "title": "Inazuma Eleven the Movie: The Ultimate Force, Team Ogre, Attacks!",
                    "release_date": "2010-12-23",
                    "status": "Released",
                    "release_dates": {
                        "results": [
                            {
                                "iso_3166_1": "DE",
                                "release_dates": [
                                    {"type": 6, "release_date": "2014-05-04T00:00:00.000Z"}
                                ],
                            },
                            {
                                "iso_3166_1": "JP",
                                "release_dates": [
                                    {
                                        "type": 3,
                                        "release_date": "2010-12-23T00:00:00.000Z",
                                        "certification": "G",
                                    },
                                    {"type": 4, "release_date": "2011-07-01T00:00:00.000Z"},
                                ],
                            },
                            {
                                "iso_3166_1": "IT",
                                "release_dates": [
                                    {"type": 3, "release_date": "2012-03-02T00:00:00.000Z"},
                                    {"type": 4, "release_date": "2013-01-15T00:00:00.000Z"},
                                ],
                            },
                        ]
                    },
                    "external_ids": {"imdb_id": "tt1846528"},
                }
            )
        elif self.path.startswith("/3/movie/603"):
            self._json(
                {
                    "id": 603,
                    "title": "The Matrix",
                    "original_title": "The Matrix",
                    "release_date": "1999-03-30",
                    "overview": "A hacker learns the truth.",
                    "runtime": 136,
                    "original_language": "en",
                    "genres": [{"id": 28, "name": "Action"}],
                    "status": "Released",
                    "homepage": "https://example.invalid/matrix",
                    "poster_path": "/poster.jpg",
                    "backdrop_path": "/backdrop.jpg",
                    "production_companies": [{"name": "Warner Bros."}],
                    "popularity": 42.5,
                    "vote_average": 8.2,
                    "vote_count": 25000,
                    "belongs_to_collection": {"id": 2344, "name": "The Matrix Collection"},
                    "alternative_titles": {"titles": [{"title": "Matrix"}]},
                    "keywords": {"keywords": [{"name": "artificial intelligence"}]},
                    "videos": {
                        "results": [{"site": "YouTube", "type": "Trailer", "key": "trailer-key"}]
                    },
                    "release_dates": {
                        "results": [
                            {
                                "iso_3166_1": "US",
                                "release_dates": [
                                    {
                                        "type": 3,
                                        "release_date": "1999-03-31T00:00:00.000Z",
                                        "certification": "R",
                                    },
                                    {
                                        "type": 4,
                                        "release_date": "1999-09-21T00:00:00.000Z",
                                    },
                                    {
                                        "type": 5,
                                        "release_date": "1999-09-21T00:00:00.000Z",
                                    },
                                ],
                            }
                        ]
                    },
                    "external_ids": {"imdb_id": "tt0133093"},
                }
            )
        else:
            self.send_response(404)
            self.end_headers()

    def _json(self, value: object) -> None:
        payload = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class _TvdbHandler(QuietHandler):
    login_body: ClassVar[dict[str, object]] = {}
    authorization = ""
    #: Search hits to answer with instead of the usual ones.
    found: ClassVar[list[dict[str, object]]] = []
    #: What a login, and any other request, is answered with.
    login_status = 200
    status = 200

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        value = json.loads(self.rfile.read(length))
        type(self).login_body = value if isinstance(value, dict) else {}
        if self.login_status != 200:
            self.send_error(self.login_status)
            return
        self._json({"data": {"token": "issued-token"}})

    def do_GET(self) -> None:
        type(self).authorization = self.headers.get("Authorization") or ""
        if self.status != 200:
            self.send_error(self.status)
            return
        if self.path.startswith("/v4/search"):
            self._json(
                {
                    "data": self.found
                    or [
                        {
                            "tvdb_id": "81189",
                            "name": "Breaking Bad",
                            "year": "2008",
                            "overview": "A chemistry teacher changes careers.",
                            "image_url": "https://artwork.invalid/bb.jpg",
                        },
                        {
                            "objectID": "series-305288",
                            "name": "Stranger Things",
                        },
                        {"name": ""},
                    ]
                }
            )
        elif self.path.startswith("/v4/series/81189/extended"):
            self._json(
                {
                    "data": {
                        "id": 81189,
                        "name": "Breaking Bad",
                        "originalLanguage": "spa",
                        "aliases": [
                            {"language": "rus", "name": "Во все тяжкие"},
                            {"language": "spa", "name": "Breaking Bad: Química"},
                            {"language": "eng", "name": "  "},
                            {"language": "eng", "name": "Breaking Bad US"},
                            {"name": "BrBa"},
                        ],
                        "firstAired": "2008-01-20",
                        "overview": "A chemistry teacher changes careers.",
                        "averageRuntime": 47,
                        "genres": [{"name": "Drama"}],
                        "status": {"name": "Ended"},
                        "originalNetwork": {"name": "AMC"},
                        "originalCountry": "usa",
                        "remoteIds": [
                            {"sourceName": "IMDB", "id": "tt0903747"},
                            {"sourceName": "TheMovieDB.com", "id": "1396"},
                        ],
                        "episodes": [
                            {
                                "id": 349232,
                                "seasonNumber": 1,
                                "number": 1,
                                "name": "Pilot",
                                "aired": "2008-01-20",
                                "runtime": 58,
                            }
                        ],
                    }
                }
            )
        else:
            self.send_response(404)
            self.end_headers()

    def _json(self, value: object) -> None:
        payload = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class _TvmazeHandler(QuietHandler):
    paths: ClassVar[list[str]] = []
    authorization = ""

    _SHOW: ClassVar[dict[str, object]] = {
        "id": 169,
        "name": "Breaking Bad",
        "language": "English",
        "premiered": "2008-01-20",
        "status": "Ended",
        "genres": ["Drama", "Crime"],
        "averageRuntime": 47,
        "runtime": None,
        "officialSite": "https://amc.invalid/bb",
        # A streaming-first record leaves `network` null and names its home
        # under `webChannel`; the adapter has to read either.
        "network": None,
        "webChannel": {"name": "AMC", "country": {"name": "United States", "code": "US"}},
        "rating": {"average": 9.5},
        "externals": {"tvrage": None, "thetvdb": 81189, "imdb": "tt0903747"},
        "image": {"medium": "https://static.invalid/bb-medium.jpg"},
        "summary": "<p>A chemistry teacher <b>&amp;</b> a student.</p>",
        "_embedded": {
            "episodes": [
                {
                    "id": 13351,
                    "season": 1,
                    "number": 1,
                    "name": "Pilot",
                    "airdate": "2008-01-20",
                    "runtime": 58,
                    "summary": "<p>Walt &amp; Jesse cook.</p>",
                },
                # A special carries a season but no number.
                {"id": 13350, "season": 0, "number": None, "name": "Making Of"},
            ]
        },
    }

    def do_GET(self) -> None:
        type(self).authorization = self.headers.get("Authorization") or ""
        type(self).paths.append(self.path)
        route, _separator, _query = self.path.partition("?")
        if route == "/search/shows":
            self._json(
                [
                    {"score": 0.9, "show": self._SHOW},
                    {"score": 0.5, "show": {"id": 2993, "name": ""}},
                    {"score": 0.1},
                ]
            )
        elif route == "/lookup/shows":
            self._json({"id": 169, "name": "Breaking Bad"})
        elif route in ("/shows/1", "/shows/169"):
            self._json(self._SHOW)
        else:
            self.send_response(404)
            self.end_headers()

    def _json(self, value: object) -> None:
        payload = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def tmdb_server() -> Iterator[str]:
    _TmdbHandler.status = 200
    with serve(_TmdbHandler) as url:
        yield f"{url}/3"


@pytest.fixture
def tvdb_server() -> Iterator[str]:
    _TvdbHandler.login_status = _TvdbHandler.status = 200
    with serve(_TvdbHandler) as url:
        yield f"{url}/v4"


@pytest.fixture
def tvmaze_server() -> Iterator[str]:
    _TvmazeHandler.paths = []
    with serve(_TvmazeHandler) as url:
        yield url


def test_tmdb_bearer_request_and_movie_mapping(tmdb_server: str) -> None:
    registry = _registry()
    adapter, normalized = registry.activate(
        "org.solarr.tmdb", 1, {"api_token": "controlled-secret", "base_url": tmdb_server}
    )

    assert adapter.probe().ok
    result = adapter.lookup(MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "603")))

    assert normalized["api_token"] == "controlled-secret"
    assert _TmdbHandler.authorization == "Bearer controlled-secret"
    assert result is not None
    assert result.title == "The Matrix"
    assert result.year == 1999
    assert result.runtime_minutes == 136
    assert MetadataIdentifier("imdb", "tt0133093") in result.identifiers
    assert result.original_language == "en"
    assert result.certification == "R"
    assert result.studio == "Warner Bros."
    assert result.trailer_id == "trailer-key"
    assert result.keywords == ("artificial intelligence",)
    assert result.images[0].remote_url.endswith("/poster.jpg")
    assert result.ratings[0].votes == 25000
    assert result.collection is not None
    assert result.collection.identifier == MetadataIdentifier("tmdb", "2344")


def test_tmdb_dates_a_movie_released_only_outside_the_preferred_country(
    tmdb_server: str,
) -> None:
    """A date the preferred country lacks is the earliest of its type anywhere,
    so a film released only abroad reaches its minimum availability (ADR-0060)."""

    adapter, _ = _registry().activate(
        "org.solarr.tmdb", 1, {"api_token": "controlled-secret", "base_url": tmdb_server}
    )

    result = adapter.lookup(
        MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "118301"))
    )

    assert result is not None
    assert result.theatrical_release == date(2010, 12, 23)
    assert result.digital_release == date(2011, 7, 1)
    assert result.physical_release is None
    # The certification stays the preferred country's, which states none.
    assert result.certification == ""
    assert movie_available(MinimumAvailability.RELEASED, result, date(2026, 10, 11))


def test_tmdb_v3_api_key_authentication(tmdb_server: str) -> None:
    registry = _registry()
    adapter, normalized = registry.activate(
        "org.solarr.tmdb", 1, {"api_key": "controlled-key", "base_url": tmdb_server}
    )

    assert adapter.probe().ok

    assert normalized["api_key"] == "controlled-key"
    assert _TmdbHandler.authorization == ""
    assert _TmdbHandler.requested_path == "/3/authentication?api_key=controlled-key"


@pytest.mark.parametrize(
    "configuration",
    ({}, {"api_token": "token-value-1", "api_key": "key-value-2"}),
)
def test_tmdb_requires_exactly_one_authentication_method(
    configuration: dict[str, str],
) -> None:
    with pytest.raises(ConfigurationError, match="exactly one TMDB API token or API key"):
        _registry().activate("org.solarr.tmdb", 1, configuration)


def test_tmdb_without_a_credential_uses_the_shared_token(
    tmdb_server: str, shared_tmdb_token: str
) -> None:
    adapter, normalized = _registry().activate("org.solarr.tmdb", 1, {"base_url": tmdb_server})

    assert adapter.probe().ok
    assert _TmdbHandler.authorization == f"Bearer {shared_tmdb_token}"
    # What the host stores never holds it, so a release can replace it.
    assert shared_tmdb_token not in normalized.values()


@pytest.mark.usefixtures("shared_tmdb_token")
def test_a_personal_tmdb_token_replaces_the_shared_one(tmdb_server: str) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.tmdb", 1, {"api_token": "controlled-secret", "base_url": tmdb_server}
    )

    assert adapter.probe().ok
    assert _TmdbHandler.authorization == "Bearer controlled-secret"


@pytest.mark.usefixtures("shared_tmdb_token")
def test_a_personal_tmdb_key_replaces_the_shared_one(tmdb_server: str) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.tmdb", 1, {"api_key": "controlled-key", "base_url": tmdb_server}
    )

    assert adapter.probe().ok
    assert _TmdbHandler.authorization == ""
    assert _TmdbHandler.requested_path == "/3/authentication?api_key=controlled-key"


_SHARED_REFUSED = (
    "TMDB refused Solarr's shared access. "
    "Add your own TMDB credential under Settings → Metadata sources."
)


@pytest.mark.parametrize(
    ("status", "configuration", "message"),
    (
        (401, {}, _SHARED_REFUSED),
        (
            429,
            {},
            (
                "Solarr's shared TMDB access is busy. Try again later, "
                "or add your own TMDB credential under Settings → Metadata sources."
            ),
        ),
        (
            401,
            {"api_token": "controlled-secret"},
            "TMDB refused the credential saved for this source.",
        ),
        (
            429,
            {"api_token": "controlled-secret"},
            "TMDB is limiting requests made with this source's credential. Try again later.",
        ),
    ),
)
@pytest.mark.usefixtures("shared_tmdb_token")
def test_tmdb_refusals_say_what_to_do(
    tmdb_server: str, status: int, configuration: dict[str, str], message: str
) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.tmdb", 1, {**configuration, "base_url": tmdb_server}
    )
    _TmdbHandler.status = status

    assert adapter.probe() == ProbeResult(False, message)
    with pytest.raises(TmdbRefused) as looked_up:
        adapter.lookup(MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "603")))
    with pytest.raises(TmdbRefused) as searched:
        adapter.search(MetadataQuery(MetadataKind.MOVIE, "matrix"))

    assert str(looked_up.value) == str(searched.value) == message


@pytest.mark.usefixtures("shared_tmdb_token")
def test_a_refused_shared_token_is_explained_through_the_host(
    tmdb_server: str, tmp_path: Path
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    service = MetadataProviderService(
        _registry(),
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    service.add(
        PluginInstance(None, "tmdb", "TMDB", "org.solarr.tmdb", 1, {"base_url": tmdb_server})
    )
    _TmdbHandler.status = 401

    with pytest.raises(ActivationError) as caught:
        service.search("tmdb", MetadataQuery(MetadataKind.MOVIE, "matrix"))

    # Credential redaction leaves the advice readable.
    assert _SHARED_REFUSED in str(caught.value)
    engine.dispose()


def test_tvdb_without_a_key_searches_and_looks_up_with_the_shared_one(
    tvdb_server: str, shared_tvdb_key: str
) -> None:
    adapter, normalized = _registry().activate("org.solarr.tvdb", 1, {"base_url": tvdb_server})

    found = adapter.search(MetadataQuery(MetadataKind.SERIES, "breaking bad"))
    looked_up = adapter.lookup(
        MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "81189"))
    )

    assert _TvdbHandler.login_body == {"apikey": shared_tvdb_key}
    assert found[0].title == "Breaking Bad"
    assert looked_up is not None
    # What the host stores never holds it, so a release can replace it.
    assert shared_tvdb_key not in normalized.values()


def test_a_pin_without_a_key_is_not_sent_with_the_shared_one(
    tvdb_server: str, shared_tvdb_key: str
) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.tvdb", 1, {"pin": "controlled-pin", "base_url": tvdb_server}
    )

    assert adapter.probe().ok
    assert _TvdbHandler.login_body == {"apikey": shared_tvdb_key}


@pytest.mark.usefixtures("shared_tvdb_key")
def test_a_personal_tvdb_key_replaces_the_shared_one(tvdb_server: str) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.tvdb",
        1,
        {"api_key": "controlled-secret", "pin": "controlled-pin", "base_url": tvdb_server},
    )

    assert adapter.probe().ok
    assert _TvdbHandler.login_body == {"apikey": "controlled-secret", "pin": "controlled-pin"}


_SHARED_TVDB_REFUSED = (
    "TheTVDB refused Solarr's shared access. "
    "Add your own TheTVDB API key under Settings → Metadata sources."
)


@pytest.mark.parametrize("refused_at", ("login", "request"))
@pytest.mark.parametrize(
    ("status", "configuration", "message"),
    (
        (401, {}, _SHARED_TVDB_REFUSED),
        (
            429,
            {},
            (
                "Solarr's shared TheTVDB access is busy. Try again later, "
                "or add your own TheTVDB API key under Settings → Metadata sources."
            ),
        ),
        (
            401,
            {"api_key": "controlled-secret"},
            "TheTVDB refused the API key or subscriber PIN saved for this source.",
        ),
        (
            429,
            {"api_key": "controlled-secret"},
            "TheTVDB is limiting requests made with this source's API key. Try again later.",
        ),
    ),
)
@pytest.mark.usefixtures("shared_tvdb_key")
def test_tvdb_refusals_say_what_to_do(
    tvdb_server: str, refused_at: str, status: int, configuration: dict[str, str], message: str
) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.tvdb", 1, {**configuration, "base_url": tvdb_server}
    )
    if refused_at == "login":
        _TvdbHandler.login_status = status
        assert adapter.probe() == ProbeResult(False, message)
    else:
        _TvdbHandler.status = status
    with pytest.raises(TvdbRefused) as looked_up:
        adapter.lookup(MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "81189")))
    with pytest.raises(TvdbRefused) as searched:
        adapter.search(MetadataQuery(MetadataKind.SERIES, "breaking bad"))

    assert str(looked_up.value) == str(searched.value) == message


def test_a_refused_shared_tvdb_key_is_explained_through_the_host(
    tvdb_server: str, shared_tvdb_key: str, tmp_path: Path
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    service = MetadataProviderService(
        _registry(),
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    service.add(
        PluginInstance(None, "tvdb", "TheTVDB", "org.solarr.tvdb", 1, {"base_url": tvdb_server})
    )
    _TvdbHandler.login_status = 401

    with pytest.raises(ActivationError) as caught:
        service.search("tvdb", MetadataQuery(MetadataKind.SERIES, "breaking bad"))

    # Credential redaction leaves the advice readable, and the key is not in it.
    assert _SHARED_TVDB_REFUSED in str(caught.value)
    assert shared_tvdb_key not in str(caught.value)
    engine.dispose()


def test_tvdb_login_bearer_request_series_and_episode_mapping(tvdb_server: str) -> None:
    registry = _registry()
    adapter, _ = registry.activate(
        "org.solarr.tvdb",
        1,
        {"api_key": "controlled-secret", "pin": "controlled-pin", "base_url": tvdb_server},
    )

    result = adapter.lookup(
        MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "81189"))
    )

    assert _TvdbHandler.login_body == {
        "apikey": "controlled-secret",
        "pin": "controlled-pin",
    }
    assert _TvdbHandler.authorization == "Bearer issued-token"
    assert result is not None
    assert result.title == "Breaking Bad"
    # Only English and original-language aliases survive (ADR-0054).
    assert [(title.title, title.source) for title in result.alternate_titles] == [
        ("Breaking Bad: Química", "tvdb"),
        ("Breaking Bad US", "tvdb"),
        ("BrBa", "tvdb"),
    ]
    assert result.network == "AMC"
    assert result.original_country == "US"
    assert result.original_language == "spa"
    assert result.episodes[0].title == "Pilot"
    assert result.episodes[0].season == 1
    assert registry.redact(
        "org.solarr.tvdb", {"api_key": "secret", "pin": "pin", "base_url": "url"}
    ) == {"api_key": "********", "pin": "********", "base_url": "url"}


@pytest.mark.parametrize(
    ("plugin_id", "configuration", "lookup"),
    (
        (
            "org.solarr.tmdb",
            {"api_token": "secret", "base_url": "{tmdb}"},
            MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "999")),
        ),
        (
            "org.solarr.tvdb",
            {"api_key": "secret", "base_url": "{tvdb}"},
            MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "999")),
        ),
    ),
)
def test_404_is_a_clean_not_found_result(
    plugin_id: str,
    configuration: dict[str, str],
    lookup: MetadataLookup,
    tmdb_server: str,
    tvdb_server: str,
) -> None:
    resolved = {
        key: value.replace("{tmdb}", tmdb_server).replace("{tvdb}", tvdb_server)
        for key, value in configuration.items()
    }
    adapter, _ = _registry().activate(plugin_id, 1, resolved)
    assert adapter.lookup(lookup) is None


def test_lifecycle_contains_probe_and_lookup_failures_without_leaking_secrets(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    registry = discover_metadata_providers(
        (
            entry_point(
                "failing",
                "tests.test_metadata_provider_conformance:failing_definition",
                "solarr.metadata_providers",
            ),
        )
    )
    service = MetadataProviderService(
        registry,
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    configuration = {"token": "controlled-secret"}

    probe = service.test("example.failing.metadata", 1, configuration)
    service.add(
        PluginInstance(
            None,
            "failing",
            "Failing",
            "example.failing.metadata",
            1,
            configuration,
        )
    )

    assert not probe.ok
    assert "controlled-secret" not in probe.message
    with pytest.raises(
        ActivationError, match="^metadata provider .Failing. lookup failed: RuntimeError: "
    ) as caught:
        service.lookup(
            "failing",
            MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "603")),
        )
    assert "controlled-secret" not in str(caught.value)
    with pytest.raises(
        ActivationError, match="^metadata provider .Failing. search failed: RuntimeError: "
    ) as caught:
        service.search("failing", MetadataQuery(MetadataKind.MOVIE, "anything"))
    assert "controlled-secret" not in str(caught.value)
    engine.dispose()


def test_a_title_two_sources_list_is_offered_once_from_the_first(
    tvdb_server: str, tvmaze_server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two series sources name one title by different ids; picking either would add it."""

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    service = MetadataProviderService(
        _registry(),
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    for key, configuration in (
        ("tvdb", {"api_key": "controlled-secret", "base_url": tvdb_server}),
        ("tvmaze", {"base_url": tvmaze_server}),
    ):
        service.add(PluginInstance(None, key, key, f"org.solarr.{key}", 1, configuration))

    def found(*hits: tuple[str, str]) -> list[tuple[str, str]]:
        records = [
            {"tvdb_id": str(number), "name": name, "year": year}
            for number, (name, year) in enumerate(hits, 1)
        ]
        monkeypatch.setattr(_TvdbHandler, "found", records)
        answer = service.discover(MetadataQuery(MetadataKind.SERIES, "breaking bad"))
        return [(hit.identifier.namespace, hit.identifier.value) for hit in answer]

    # TVmaze lists Breaking Bad, 2008.
    assert found(("BREAKING  BAD", "2008")) == [("tvdb", "1")]
    # Another year, or a year not stated, may be another series.
    assert found(("Breaking Bad", "1999")) == [("tvdb", "1"), ("tvmaze", "169")]
    assert found(("Breaking Bad", "")) == [("tvdb", "1"), ("tvmaze", "169")]
    # One source's own namesakes both stay.
    assert found(("Breaking Bad", "2008"), ("Breaking Bad", "2008")) == [
        ("tvdb", "1"),
        ("tvdb", "2"),
    ]
    engine.dispose()


def test_a_search_answers_from_the_sources_that_work(tmdb_server: str, tmp_path: Path) -> None:
    """One refused source does not hide another's titles, and is named only when none answers."""

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    service = MetadataProviderService(
        _registry(),
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    movies = MetadataQuery(MetadataKind.MOVIE, "matrix")
    for key, base_url in (("broken", "http://127.0.0.1:9/3"), ("working", tmdb_server)):
        service.add(
            PluginInstance(
                None,
                key,
                key.title(),
                "org.solarr.tmdb",
                1,
                {"api_token": "controlled-secret", "base_url": base_url},
            )
        )

    assert [found.title for found in service.discover(movies)] == ["The Matrix"]

    service.remove("working")
    with pytest.raises(ActivationError, match="Broken"):
        service.discover(movies)
    engine.dispose()


def test_service_resolve_requires_a_capable_configured_provider(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    service = MetadataProviderService(
        _registry(),
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    request = MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tmdb", "603"))

    with pytest.raises(LookupError, match="movie/tmdb"):
        service.resolve(request)
    engine.dispose()


def test_tmdb_search_answers_choosable_candidates_and_skips_unusable_rows(
    tmdb_server: str,
) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.tmdb", 1, {"api_token": "controlled-secret", "base_url": tmdb_server}
    )

    candidates = adapter.search(MetadataQuery(MetadataKind.MOVIE, "matrix"))
    other_kind = adapter.search(MetadataQuery(MetadataKind.SERIES, "matrix"))

    # A row with no title cannot be chosen or added, so it is dropped rather
    # than shown as a blank option.
    assert len(candidates) == 1
    assert candidates[0].identifier == MetadataIdentifier("tmdb", "603")
    assert candidates[0].title == "The Matrix"
    assert candidates[0].year == 1999
    assert candidates[0].poster_url.endswith("/poster.jpg")
    # A provider answers only for the kinds it declares.
    assert other_kind == ()


def test_tvdb_search_reads_both_spellings_of_a_series_id(tvdb_server: str) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.tvdb", 1, {"api_key": "controlled-secret", "base_url": tvdb_server}
    )

    candidates = adapter.search(MetadataQuery(MetadataKind.SERIES, "b"))

    assert [candidate.identifier.value for candidate in candidates] == ["81189", "305288"]
    assert candidates[0].year == 2008
    assert candidates[0].poster_url == "https://artwork.invalid/bb.jpg"
    assert adapter.search(MetadataQuery(MetadataKind.MOVIE, "b")) == ()


def test_tvdb_search_lists_the_title_asked_for_before_loose_matches(
    tvdb_server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As the live API answered "frieren" on 2026-12-26: German "Frieden" first.
    names = ("Labyrinth of Peace", "Star Route: Extras", "Haunted", "Star  Route")
    monkeypatch.setattr(
        _TvdbHandler,
        "found",
        [{"tvdb_id": str(number), "name": name} for number, name in enumerate(names, 1)],
    )
    adapter, _ = _registry().activate(
        "org.solarr.tvdb", 1, {"api_key": "controlled-secret", "base_url": tvdb_server}
    )

    candidates = adapter.search(MetadataQuery(MetadataKind.SERIES, "star route"))

    # The title itself, one holding it, then the rest as TheTVDB ranked them.
    assert [candidate.identifier.value for candidate in candidates] == ["4", "2", "1", "3"]


def test_a_search_limit_is_honoured_by_the_adapter(tvdb_server: str) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.tvdb", 1, {"api_key": "controlled-secret", "base_url": tvdb_server}
    )

    assert len(adapter.search(MetadataQuery(MetadataKind.SERIES, "b", limit=1))) == 1


def test_tvmaze_needs_no_credential_and_maps_a_series(tvmaze_server: str) -> None:
    # Every configuration field is optional: the point of this provider is that
    # a fresh install resolves series before an operator holds any key.
    adapter, normalized = _registry().activate("org.solarr.tvmaze", 1, {"base_url": tvmaze_server})

    assert adapter.probe().ok
    assert _TvmazeHandler.authorization == ""
    assert "api_key" not in normalized and "api_token" not in normalized

    result = adapter.lookup(
        MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvmaze", "169"))
    )

    assert result is not None
    assert result.title == "Breaking Bad"
    assert result.year == 2008
    assert result.runtime_minutes == 47
    assert result.status == "Ended"
    assert result.genres == ("Drama", "Crime")
    # `network` is null on this record, so the broadcaster comes from webChannel.
    assert result.network == "AMC"
    assert result.original_country == "US"
    assert result.original_language == "English"
    assert result.website == "https://amc.invalid/bb"
    assert MetadataIdentifier("tvdb", "81189") in result.identifiers
    assert MetadataIdentifier("imdb", "tt0903747") in result.identifiers
    assert result.images[0].remote_url == "https://static.invalid/bb-medium.jpg"
    assert result.ratings[0].source == "tvmaze"
    assert result.ratings[0].value == 9.5
    # Summaries arrive as HTML and are stored as the plain text the host renders.
    assert result.overview == "A chemistry teacher & a student."
    # The unnumbered special is dropped rather than given an invented number.
    assert len(result.episodes) == 1
    assert result.episodes[0].season == 1
    assert result.episodes[0].number == 1
    assert result.episodes[0].title == "Pilot"
    assert result.episodes[0].overview == "Walt & Jesse cook."
    assert result.episodes[0].runtime_minutes == 58


@pytest.mark.parametrize(
    ("show", "country"),
    [
        # A broadcaster states its country; it leads a web channel.
        (
            {"network": {"country": {"code": "GB"}}, "webChannel": {"country": {"code": "US"}}},
            "GB",
        ),
        # A global streamer states none: the origin is unknown, not guessed.
        ({"network": None, "webChannel": {"name": "Netflix", "country": None}}, ""),
        ({}, ""),
    ],
)
def test_tvmaze_origin_country_comes_from_the_broadcaster(
    show: dict[str, object], country: str
) -> None:
    from solarr.builtins import _tvmaze

    assert _tvmaze._country(show) == country


def test_tvmaze_translates_an_external_id_before_reading_the_catalog(tvmaze_server: str) -> None:
    adapter, _ = _registry().activate("org.solarr.tvmaze", 1, {"base_url": tvmaze_server})

    result = adapter.lookup(
        MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "81189"))
    )

    # The lookup endpoint takes no `embed`, so an external id costs the extra
    # hop rather than resolving a series with no episodes.
    assert _TvmazeHandler.paths == [
        "/lookup/shows?thetvdb=81189",
        "/shows/169?embed%5B%5D=episodes&embed%5B%5D=akas",
    ]
    assert result is not None
    assert result.episodes[0].title == "Pilot"


def test_tvmaze_declines_the_kinds_and_namespaces_it_does_not_hold(tvmaze_server: str) -> None:
    adapter, _ = _registry().activate("org.solarr.tvmaze", 1, {"base_url": tvmaze_server})

    movie = MetadataLookup(MetadataKind.MOVIE, MetadataIdentifier("tvmaze", "169"))
    foreign = MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tmdb", "1396"))

    assert adapter.lookup(movie) is None
    assert adapter.lookup(foreign) is None
    assert adapter.search(MetadataQuery(MetadataKind.MOVIE, "breaking")) == ()
    # A declined request is answered without troubling the provider at all.
    assert _TvmazeHandler.paths == []


def test_tvmaze_search_answers_choosable_candidates_and_skips_unusable_rows(
    tvmaze_server: str,
) -> None:
    adapter, _ = _registry().activate("org.solarr.tvmaze", 1, {"base_url": tvmaze_server})

    candidates = adapter.search(MetadataQuery(MetadataKind.SERIES, "breaking bad"))

    # A titleless hit and a hit with no show at all cannot be chosen from.
    assert len(candidates) == 1
    assert candidates[0].identifier == MetadataIdentifier("tvmaze", "169")
    assert candidates[0].title == "Breaking Bad"
    assert candidates[0].year == 2008
    assert candidates[0].poster_url == "https://static.invalid/bb-medium.jpg"
    assert candidates[0].overview == "A chemistry teacher & a student."
    assert _TvmazeHandler.paths == ["/search/shows?q=breaking%20bad"]


def test_tvmaze_404_is_a_clean_not_found_result(tvmaze_server: str) -> None:
    adapter, _ = _registry().activate("org.solarr.tvmaze", 1, {"base_url": tvmaze_server})

    assert (
        adapter.lookup(MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvmaze", "999")))
        is None
    )
