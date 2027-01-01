from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta

import pytest

from solarr_plugin_api import (
    CAPABILITIES_RETRY,
    CAPABILITIES_TTL,
    DOWNLOAD_CLIENT_KIND,
    INDEXER_KIND,
    MEDIA_SERVER_KIND,
    METADATA_PROVIDER_KIND,
    NOTIFIER_KIND,
    SEARCH_KIND_AUDIOBOOK,
    ActivityItem,
    ActivitySnapshot,
    ActivityTarget,
    AuthenticatingMediaServer,
    CapabilityCachingIndexer,
    ConfigChoice,
    ConfigField,
    ConfigurationUpgrade,
    DownloadClient,
    DownloadClientDefinition,
    DownloadClientInspection,
    DownloadHandle,
    DownloadRequest,
    DownloadState,
    DownloadStatus,
    DownloadTelemetry,
    EpisodeMetadata,
    FeedIndexer,
    FeedRequest,
    Indexer,
    IndexerDefinition,
    IndexerQuery,
    KindScopedIndexer,
    MediaServerDefinition,
    MediaServerUser,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataProviderDefinition,
    MetadataResult,
    NotificationEvent,
    Notifier,
    NotifierDefinition,
    PluginManifest,
    ProbeResult,
    QuickConnectChallenge,
    QuickConnectMediaServer,
    QuickConnectState,
    Release,
    SeedingIndexer,
)


def _manifest(kind: str) -> PluginManifest:
    return PluginManifest("example.plugin", 1, "1.0", 1, frozenset({"probe"}), (), kind=kind)


def _indexer_factory(_configuration: Mapping[str, str]) -> Indexer:
    raise NotImplementedError


def _client_factory(_configuration: Mapping[str, str]) -> DownloadClient:
    raise NotImplementedError


def _notifier_factory(_configuration: Mapping[str, str]) -> Notifier:
    raise NotImplementedError


def _media_server_factory(_configuration: Mapping[str, str]):
    raise NotImplementedError


def test_manifest_rejects_duplicate_configuration_names() -> None:
    with pytest.raises(ValueError, match="unique"):
        PluginManifest(
            "example.indexer",
            1,
            "1.0",
            1,
            frozenset({"search"}),
            (ConfigField("url"), ConfigField("url")),
            kind=INDEXER_KIND,
        )


def test_destination_fields_default_to_empty() -> None:
    assert ConfigField("token", secret=True).destination_fields == ()


def test_manifest_accepts_secret_destination_metadata() -> None:
    manifest = PluginManifest(
        "example.indexer",
        1,
        "1.0",
        1,
        frozenset({"search"}),
        (
            ConfigField("url"),
            ConfigField("token", secret=True, destination_fields=("url",)),
        ),
        kind=INDEXER_KIND,
    )

    assert manifest.configuration[1].destination_fields == ("url",)


def test_presentation_metadata_is_optional_and_carried() -> None:
    bare = ConfigField("url")
    assert (bare.label, bare.help, bare.example, bare.default, bare.choices) == (
        None,
        None,
        None,
        None,
        (),
    )
    described = ConfigField(
        "surface",
        label="Payload format",
        help="Which application's webhook payload to send.",
        choices=(ConfigChoice("sonarr", "Sonarr"), ConfigChoice("radarr", "Radarr")),
    )
    assert described.choices[1].label == "Radarr"
    manifest = PluginManifest(
        "example.indexer",
        1,
        "1.0",
        1,
        frozenset({"search"}),
        (ConfigField("timeout", False, default="10", example="10"),),
        kind=INDEXER_KIND,
        display_name="Example",
    )
    assert manifest.display_name == "Example"
    assert manifest.configuration[0].default == "10"


@pytest.mark.parametrize(
    "build",
    (
        lambda: ConfigField("url", label=" "),
        lambda: ConfigField("url", help=""),
        lambda: ConfigField("url", False, example=" "),
        lambda: ConfigChoice("", "Blank"),
        lambda: ConfigChoice("blank", " "),
    ),
)
def test_presentation_metadata_rejects_blank_words(build: Callable[[], object]) -> None:
    with pytest.raises(ValueError, match="non-blank"):
        build()


def test_presentation_metadata_rejects_meaningless_defaults_and_choices() -> None:
    with pytest.raises(ValueError, match="optional non-secret"):
        ConfigField("url", default="http://localhost")
    with pytest.raises(ValueError, match="optional non-secret"):
        ConfigField("token", False, secret=True, default="x")
    with pytest.raises(ValueError, match="secret"):
        ConfigField("token", secret=True, choices=(ConfigChoice("a", "A"),))
    with pytest.raises(ValueError, match="unique"):
        ConfigField("mode", choices=(ConfigChoice("a", "A"), ConfigChoice("a", "B")))
    # A default is what blank means; a suggestion is what a new form is filled with.
    with pytest.raises(ValueError, match="suggest"):
        ConfigField("category", False, default="a", suggested="b")
    with pytest.raises(ValueError, match="suggest"):
        ConfigField("category", suggested="b")
    with pytest.raises(ValueError, match="one of"):
        ConfigField("mode", False, default="c", choices=(ConfigChoice("a", "A"),))
    with pytest.raises(ValueError, match="must declare a default"):
        ConfigField("mode", False, choices=(ConfigChoice("a", "A"),))
    with pytest.raises(ValueError, match="non-blank"):
        PluginManifest(
            "example.indexer",
            1,
            "1.0",
            1,
            frozenset(),
            (),
            kind=INDEXER_KIND,
            display_name=" ",
        )


def test_config_field_rejects_destinations_on_non_secret_fields_and_duplicates() -> None:
    with pytest.raises(ValueError, match="secret"):
        ConfigField("token", destination_fields=("url",))
    with pytest.raises(ValueError, match="unique"):
        ConfigField("token", secret=True, destination_fields=("url", "url"))
    with pytest.raises(ValueError, match="non-blank"):
        ConfigField("token", secret=True, destination_fields=(" ",))


@pytest.mark.parametrize(
    "configuration",
    (
        (ConfigField("token", secret=True, destination_fields=("missing",)),),
        (
            ConfigField("url", secret=True),
            ConfigField("token", secret=True, destination_fields=("url",)),
        ),
    ),
)
def test_manifest_rejects_invalid_secret_destination_metadata(
    configuration: tuple[ConfigField, ...],
) -> None:
    with pytest.raises(ValueError, match="non-secret"):
        PluginManifest(
            "example.indexer",
            1,
            "1.0",
            1,
            frozenset({"search"}),
            configuration,
            kind=INDEXER_KIND,
        )


def test_manifest_requires_an_explicit_kind() -> None:
    with pytest.raises(TypeError):
        PluginManifest("example.plugin", 1, "1.0", 1, frozenset(), ())  # ty: ignore[missing-argument] -- the test asserts the runtime refusal


def test_manifest_rejects_blank_kind_but_accepts_any_named_kind() -> None:
    with pytest.raises(ValueError, match="kind"):
        _manifest("  ")
    assert _manifest("future-kind").kind == "future-kind"


def test_definitions_reject_manifests_of_the_wrong_kind() -> None:
    with pytest.raises(ValueError, match="indexer"):
        IndexerDefinition(_manifest("download-client"), _indexer_factory)
    with pytest.raises(ValueError, match="download-client"):
        DownloadClientDefinition(_manifest("indexer"), _client_factory)
    with pytest.raises(ValueError, match="media-server"):
        MediaServerDefinition(_manifest("indexer"), _media_server_factory)
    assert IndexerDefinition(_manifest("indexer"), _indexer_factory).manifest.kind == "indexer"
    assert (
        DownloadClientDefinition(_manifest("download-client"), _client_factory).manifest.kind
        == "download-client"
    )
    assert (
        MediaServerDefinition(_manifest(MEDIA_SERVER_KIND), _media_server_factory).manifest.kind
        == MEDIA_SERVER_KIND
    )


def test_release_rejects_negative_size() -> None:
    with pytest.raises(ValueError, match="negative"):
        Release("Release", "https://example.invalid/download", size=-1, protocol="torrent")


def test_release_requires_a_named_protocol() -> None:
    with pytest.raises(TypeError):
        Release("Release", "https://example.invalid/download")  # ty: ignore[missing-argument] -- the test asserts the runtime refusal
    with pytest.raises(ValueError, match="protocol"):
        Release("Release", "https://example.invalid/download", protocol=" ")


def test_manifest_capabilities_are_read_case_insensitively() -> None:
    """A client declaring ``Torrent`` accepts a ``torrent`` release."""

    manifest = PluginManifest(
        "example.client",
        1,
        "1.0",
        1,
        frozenset({"probe", "Download", " Torrent "}),
        (),
        kind="download-client",
    )
    release = Release("R", "https://example.invalid/d", protocol="torrent")

    assert manifest.capabilities == {"probe", "download", "torrent"}
    assert frozenset({"download", release.protocol}) <= manifest.capabilities


def test_release_protocol_is_read_case_insensitively() -> None:
    """The host compares the protocol by name, so ``Torrent`` is ``torrent``."""

    assert Release("R", "https://example.invalid/d", protocol=" Torrent ").protocol == "torrent"
    assert Release("R", "https://example.invalid/d", protocol="USENET").protocol == "usenet"


def test_release_publish_date_must_carry_a_timezone() -> None:
    with pytest.raises(ValueError, match="timezone"):
        Release(
            "Release",
            "https://example.invalid/download",
            protocol="usenet",
            published=datetime(2026, 10, 18),  # noqa: DTZ001 -- the test asserts the refusal
        )
    aware = datetime(2026, 10, 18, tzinfo=UTC)
    assert Release("R", "https://example.invalid/d", protocol="usenet", published=aware).published


def test_feed_request_needs_no_query_and_a_positive_limit() -> None:
    assert FeedRequest() == FeedRequest((), 100)
    with pytest.raises(ValueError, match="limit"):
        FeedRequest(limit=0)


def test_feed_reading_is_an_optional_runtime_capability() -> None:
    class SearchOnly:
        def search(self, _query: object) -> tuple[Release, ...]:
            return ()

    class Feed:
        def recent(self, request: FeedRequest, timeout: float) -> tuple[Release, ...]:
            del request, timeout
            return ()

    assert not isinstance(SearchOnly(), FeedIndexer)
    assert isinstance(Feed(), FeedIndexer)


def test_cached_capabilities_are_an_optional_runtime_capability() -> None:
    class Caching:
        def read_capabilities(self, timeout: float) -> object:
            del timeout
            return ()

        def adopt_capabilities(self, capabilities: object) -> None:
            del capabilities

    assert isinstance(Caching(), CapabilityCachingIndexer)
    assert not isinstance(object(), CapabilityCachingIndexer)
    assert CAPABILITIES_RETRY < CAPABILITIES_TTL == timedelta(days=7)


def test_minimum_seeders_is_an_optional_runtime_capability() -> None:
    class Seeding:
        def minimum_seeders(self) -> int:
            return 1

    assert isinstance(Seeding(), SeedingIndexer)
    assert not isinstance(object(), SeedingIndexer)


def test_audiobook_searching_is_additive() -> None:
    class Scoped:
        def searches(self, kind: str) -> bool:
            return kind == SEARCH_KIND_AUDIOBOOK

    assert SEARCH_KIND_AUDIOBOOK == "audiobook"
    assert IndexerQuery("Dune").author == ""
    assert (IndexerQuery("Dune").search_title, IndexerQuery("Dune").respelled) == ("", False)
    assert FeedRequest().kind == ""
    assert FeedRequest((3030,), 100, SEARCH_KIND_AUDIOBOOK).kind == "audiobook"
    assert IndexerQuery("Dune", author="Frank Herbert").author == "Frank Herbert"
    assert isinstance(Scoped(), KindScopedIndexer)
    assert not isinstance(object(), KindScopedIndexer)


def test_download_values_validate() -> None:
    with pytest.raises(ValueError, match="handle"):
        DownloadHandle(" ")
    release = Release("Release", "https://example.invalid/download", protocol="torrent")
    request = DownloadRequest(release, "solarr")
    assert request.category == "solarr"
    status = DownloadStatus(DownloadHandle("abc"), DownloadState.COMPLETED, files=("/a/b.mkv",))
    assert status.state is DownloadState.COMPLETED
    assert status.telemetry is None
    assert not status.stalled
    stalled = DownloadStatus(DownloadHandle("abc"), DownloadState.DOWNLOADING, stalled=True)
    assert stalled.stalled
    assert stalled.state is DownloadState.DOWNLOADING
    assert DownloadTelemetry().file_names == ()
    assert ProbeResult(True, "ok").ok


def test_download_client_inspection_is_an_optional_runtime_capability() -> None:
    class SummaryOnly:
        pass

    class Inspectable:
        def inspect(self, handle: DownloadHandle) -> DownloadStatus:
            return DownloadStatus(handle, DownloadState.DOWNLOADING)

    assert not isinstance(SummaryOnly(), DownloadClientInspection)
    assert isinstance(Inspectable(), DownloadClientInspection)


def test_metadata_values_are_immutable_and_validate_catalog_shape() -> None:
    identifier = MetadataIdentifier("tvdb", "81189")
    episode = EpisodeMetadata(identifier, 1, 1, "Pilot")
    result = MetadataResult(
        MetadataKind.SERIES,
        "Breaking Bad",
        (identifier,),
        year=2008,
        episodes=(episode,),
    )

    assert MetadataLookup(MetadataKind.SERIES, identifier).identifier == identifier
    assert result.episodes == (episode,)
    with pytest.raises(AttributeError):
        result.title = "Changed"  # ty: ignore[invalid-assignment] -- the test asserts the runtime refusal
    with pytest.raises(ValueError, match="movie metadata"):
        MetadataResult(MetadataKind.MOVIE, "Movie", (identifier,), episodes=(episode,))
    with pytest.raises(ValueError, match="metadata-provider"):
        MetadataProviderDefinition(_manifest("indexer"), _metadata_factory)


def test_media_server_activity_values_reject_incomplete_or_ambiguous_shapes() -> None:
    now = datetime.now(UTC)
    item = ActivityItem("episode", (1, 1), False, now)
    target = ActivityTarget("series", "series", (), (item,), False, now)

    assert ActivitySnapshot(now, ("user",), (target,)).targets == (target,)
    with pytest.raises(ValueError, match="at least one user"):
        ActivitySnapshot(now, (), (target,))
    with pytest.raises(ValueError, match="unique"):
        ActivitySnapshot(now, ("user", "user"), (target,))
    with pytest.raises(ValueError, match="locators must be unique"):
        ActivityTarget("series", "series", (), (item, item), False, now)
    with pytest.raises(ValueError, match="locator does not match"):
        ActivityTarget("movie", "movie", (), (item,), False, now)
    with pytest.raises(ValueError, match="identifier namespaces must be unique"):
        ActivityTarget(
            "series",
            "series",
            (MetadataIdentifier("TMDB", "1"), MetadataIdentifier("tmdb", "2")),
            (item,),
            False,
            now,
        )
    with pytest.raises(TypeError, match="watched state"):
        ActivityItem("episode", (1, 1), 0, now)  # ty: ignore[invalid-argument-type] -- the test asserts the runtime refusal
    with pytest.raises(ValueError, match="timezone-aware"):
        ActivitySnapshot(now.replace(tzinfo=None), ("user",), (target,))


def _metadata_factory(_configuration: Mapping[str, str]):
    raise NotImplementedError


def test_metadata_definition_accepts_its_own_kind() -> None:
    assert (
        MetadataProviderDefinition(
            _manifest(METADATA_PROVIDER_KIND), _metadata_factory
        ).manifest.kind
        == METADATA_PROVIDER_KIND
    )


def test_notification_values_and_definition_validate() -> None:
    from datetime import UTC, datetime

    event = NotificationEvent(
        "download.imported",
        datetime(2026, 8, 23, 12, tzinfo=UTC),
        {"target": {"kind": "movie", "title": "The Matrix"}},
    )

    assert event.payload == {"target": {"kind": "movie", "title": "The Matrix"}}
    with pytest.raises(ValueError, match="timezone"):
        NotificationEvent("download.imported", datetime(2026, 8, 23, 12), {})  # noqa: DTZ001
    with pytest.raises(ValueError, match="notifier"):
        NotifierDefinition(_manifest("indexer"), _notifier_factory)
    assert (
        NotifierDefinition(_manifest(NOTIFIER_KIND), _notifier_factory).manifest.kind
        == NOTIFIER_KIND
    )


def test_a_call_deadline_inside_another_never_outlasts_it() -> None:
    from solarr_plugin_api import call_deadline, deadline_remaining

    assert deadline_remaining() is None
    with call_deadline(0.2):
        outer = deadline_remaining()
        with call_deadline(60):
            inner = deadline_remaining()
    assert outer is not None and 0 < outer <= 0.2
    assert inner is not None and inner <= outer
    assert deadline_remaining() is None


def _rename(from_version: int, configuration: Mapping[str, str], /) -> Mapping[str, str]:
    converted = dict(configuration)
    converted["address"] = converted.pop("url")
    return converted


_DEFINITIONS: tuple[tuple[type, str, Callable[..., object]], ...] = (
    (IndexerDefinition, INDEXER_KIND, _indexer_factory),
    (DownloadClientDefinition, DOWNLOAD_CLIENT_KIND, _client_factory),
    (MetadataProviderDefinition, METADATA_PROVIDER_KIND, _indexer_factory),
    (NotifierDefinition, NOTIFIER_KIND, _notifier_factory),
    (MediaServerDefinition, MEDIA_SERVER_KIND, _media_server_factory),
)


@pytest.mark.parametrize(("definition_type", "kind", "factory"), _DEFINITIONS)
def test_two_argument_definitions_still_build_without_a_conversion(
    definition_type: type, kind: str, factory: Callable[..., object]
) -> None:
    definition = definition_type(_manifest(kind), factory)

    assert definition.upgrade_configuration is None


@pytest.mark.parametrize(("definition_type", "kind", "factory"), _DEFINITIONS)
def test_every_definition_carries_a_settings_conversion_by_keyword(
    definition_type: type, kind: str, factory: Callable[..., object]
) -> None:
    definition = definition_type(_manifest(kind), factory, upgrade_configuration=_rename)

    assert definition.upgrade_configuration is _rename
    with pytest.raises(TypeError):
        definition_type(_manifest(kind), factory, _rename)


def test_a_settings_conversion_is_a_plain_function() -> None:
    upgrade: ConfigurationUpgrade = _rename

    assert upgrade(1, {"url": "http://x", "token": "t"}) == {"address": "http://x", "token": "t"}


def test_release_statements_are_optional_and_kept_stripped() -> None:
    plain = Release("R", "https://example.invalid/d", protocol="torrent")
    assert (
        plain.author,
        plain.book_title,
        plain.languages,
        plain.lead_narrator,
        plain.runtime_minutes,
        plain.abridged,
        plain.asin,
    ) == ("", "", (), "", None, None, "")

    stated = Release(
        "R",
        "https://example.invalid/d",
        protocol="torrent",
        author=" Frank Herbert ",
        book_title=" Dune ",
        languages=("English", " ", "English ", "German"),
        lead_narrator=" Scott Brick ",
        runtime_minutes=1262,
        abridged=False,
        asin=" b002v1of70 ",
    )
    assert (stated.author, stated.book_title, stated.lead_narrator) == (
        "Frank Herbert",
        "Dune",
        "Scott Brick",
    )
    assert stated.languages == ("English", "German")
    assert (stated.runtime_minutes, stated.abridged, stated.asin) == (1262, False, "B002V1OF70")

    with pytest.raises(TypeError, match="languages"):
        Release("R", "https://example.invalid/d", protocol="torrent", languages="English")  # ty: ignore[invalid-argument-type] -- the test asserts the runtime refusal
    with pytest.raises(ValueError, match="runtime_minutes"):
        Release("R", "https://example.invalid/d", protocol="torrent", runtime_minutes=0)
    with pytest.raises(TypeError, match="runtime_minutes"):
        Release("R", "https://example.invalid/d", protocol="torrent", runtime_minutes=True)
    with pytest.raises(TypeError, match="abridged"):
        Release("R", "https://example.invalid/d", protocol="torrent", abridged="no")  # ty: ignore[invalid-argument-type] -- the test asserts the runtime refusal
    with pytest.raises(ValueError, match="asin"):
        Release("R", "https://example.invalid/d", protocol="torrent", asin="UNKNOWN")
    with pytest.raises(TypeError, match="asin"):
        Release("R", "https://example.invalid/d", protocol="torrent", asin=123)  # ty: ignore[invalid-argument-type] -- the test asserts the runtime refusal


def test_release_nfo_fields_and_protocol_validate() -> None:
    from solarr_plugin_api import NfoIndexer, ReleaseNfo

    plain = Release("R", "https://example.invalid/d", protocol="usenet")
    assert (plain.guid, plain.has_nfo) == ("", None)
    with_guid = Release(
        "R", "https://example.invalid/d", protocol="usenet", guid=" abc ", has_nfo=True
    )
    assert (with_guid.guid, with_guid.has_nfo) == ("abc", True)
    with pytest.raises(TypeError, match="guid"):
        Release("R", "https://example.invalid/d", protocol="usenet", guid=123)  # ty: ignore[invalid-argument-type] -- runtime check
    with pytest.raises(TypeError, match="has_nfo"):
        Release("R", "https://example.invalid/d", protocol="usenet", has_nfo="yes")  # ty: ignore[invalid-argument-type] -- runtime check

    nfo = ReleaseNfo(
        "ok",
        text="Narrator: Scott Brick",
        retry_after_seconds=30,
        lead_narrator=" Scott Brick ",
        runtime_minutes=720,
        abridged=False,
        asin=" b002v1of70 ",
    )
    assert (
        nfo.status,
        nfo.retry_after_seconds,
        nfo.lead_narrator,
        nfo.runtime_minutes,
        nfo.abridged,
        nfo.asin,
    ) == ("ok", 30.0, "Scott Brick", 720, False, "B002V1OF70")

    with pytest.raises(ValueError, match="status"):
        ReleaseNfo("broken")  # ty: ignore[invalid-argument-type] -- runtime check
    with pytest.raises(ValueError, match="retry_after_seconds"):
        ReleaseNfo("rate_limited", retry_after_seconds=-1.0)
    with pytest.raises(ValueError, match="retry_after_seconds"):
        ReleaseNfo("rate_limited", retry_after_seconds=float("inf"))
    with pytest.raises(TypeError, match="retry_after_seconds"):
        ReleaseNfo("rate_limited", retry_after_seconds=True)
    with pytest.raises(ValueError, match="runtime_minutes"):
        ReleaseNfo("ok", runtime_minutes=0)
    with pytest.raises(TypeError, match="runtime_minutes"):
        ReleaseNfo("ok", runtime_minutes=False)
    with pytest.raises(TypeError, match="abridged"):
        ReleaseNfo("ok", abridged="false")  # ty: ignore[invalid-argument-type] -- runtime check
    with pytest.raises(ValueError, match="asin"):
        ReleaseNfo("ok", asin="INVALID")

    class _Adapter:
        def read_nfo(self, release: Release, timeout: float) -> ReleaseNfo:
            return ReleaseNfo("missing")

    assert isinstance(_Adapter(), NfoIndexer)
    assert not isinstance(object(), NfoIndexer)


def test_media_server_auth_and_quick_connect_contracts() -> None:
    user = MediaServerUser("jf-1", "Alice", disabled=False)
    assert user == MediaServerUser("jf-1", "Alice")
    with pytest.raises(ValueError, match="user ID"):
        MediaServerUser("  ", "Alice")
    with pytest.raises(ValueError, match="username"):
        MediaServerUser("jf-1", "")
    with pytest.raises(TypeError, match="disabled"):
        MediaServerUser("jf-1", "Alice", disabled="yes")  # ty: ignore[invalid-argument-type] -- runtime check

    challenge = QuickConnectChallenge("super-secret-value", "123456")
    assert "super-secret-value" not in repr(challenge)
    assert "123456" in repr(challenge)
    with pytest.raises(ValueError, match="secret"):
        QuickConnectChallenge(" ", "123456")
    with pytest.raises(ValueError, match="code"):
        QuickConnectChallenge("secret", "")

    class _Adapter:
        def list_users(self) -> tuple[MediaServerUser, ...]:
            return (user,)

        def authenticate_user(self, username: str, password: str) -> MediaServerUser | None:
            return user if (username, password) == ("Alice", "pw") else None

        def quick_connect_enabled(self) -> bool:
            return True

        def start_quick_connect(self) -> QuickConnectChallenge:
            return challenge

        def check_quick_connect(self, secret: str) -> QuickConnectState:
            return "authenticated" if secret == challenge.secret else "pending"

        def complete_quick_connect(self, secret: str) -> MediaServerUser | None:
            return user if secret == challenge.secret else None

    adapter = _Adapter()
    assert isinstance(adapter, AuthenticatingMediaServer)
    assert isinstance(adapter, QuickConnectMediaServer)
