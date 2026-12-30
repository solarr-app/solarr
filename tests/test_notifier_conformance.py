from __future__ import annotations

import json
import logging
import sys
from collections.abc import Generator, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar, cast

import pytest

from solarr.host import WriteCoordinator
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.notifications import NotifierService
from solarr.plugins.registry import (
    ActivationError,
    ConfigurationError,
    PluginRegistry,
    discover_notifiers,
)
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    NOTIFIER_KIND,
    ConfigField,
    ImportNotificationPayload,
    NotificationCustomFormat,
    NotificationDownload,
    NotificationEvent,
    NotificationFile,
    NotificationItem,
    NotificationLanguage,
    NotificationRelease,
    NotificationSubject,
    NotificationSubjectKind,
    Notifier,
    NotifierDefinition,
    PluginManifest,
    ProbeResult,
)

from .conftest import QuietHandler, entry_point, serve


def _registry():
    return discover_notifiers(
        (entry_point("webhook", "solarr.compat.webhook:definition", "solarr.notifiers"),)
    )


class _WebhookHandler(QuietHandler):
    bodies: ClassVar[list[dict[str, object]]] = []
    secrets: ClassVar[list[str]] = []

    def do_HEAD(self) -> None:
        self.send_response(204)
        self.end_headers()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        decoded: object = json.loads(self.rfile.read(length))
        if isinstance(decoded, dict):
            type(self).bodies.append(cast(dict[str, object], decoded))
        type(self).secrets.append(self.headers.get("X-Controlled-Secret") or "")
        self.send_response(204)
        self.end_headers()


class _RedirectedWebhookHandler(QuietHandler):
    requests: ClassVar[list[tuple[str, str]]] = []

    def do_HEAD(self) -> None:
        type(self).requests.append(("HEAD", self.headers.get("X-Controlled-Secret") or ""))
        self.send_response(204)
        self.end_headers()

    def do_GET(self) -> None:
        type(self).requests.append(("GET", self.headers.get("X-Controlled-Secret") or ""))
        self.send_response(204)
        self.end_headers()


class _RedirectingWebhookHandler(QuietHandler):
    target_url: ClassVar[str] = ""

    def _redirect(self) -> None:
        self.send_response(302)
        self.send_header("Location", f"{type(self).target_url}/delivered")
        self.end_headers()

    def do_HEAD(self) -> None:
        self._redirect()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        self.rfile.read(length)
        self._redirect()


@pytest.fixture
def webhook_server() -> Iterator[str]:
    _WebhookHandler.bodies = []
    _WebhookHandler.secrets = []
    with serve(_WebhookHandler) as url:
        yield url


def _event(surface: str) -> NotificationEvent:
    movie = surface == "radarr"
    subject = NotificationSubject(
        NotificationSubjectKind.MOVIE if movie else NotificationSubjectKind.SERIES,
        1,
        "The Matrix" if movie else "Breaking Bad",
        1999 if movie else 2008,
        "/movies/The Matrix (1999)" if movie else "/tv/Breaking Bad",
        (
            {"tmdb": "603", "imdb": "tt0133093"}
            if movie
            else {"tvdb": "81189", "tvmaze": "169", "tmdb": "1396", "imdb": "tt0903747"}
        ),
        title_slug="the-matrix" if movie else "breaking-bad",
        overview="A hacker learns the truth." if movie else "A chemistry teacher changes careers.",
        release_date="1999-03-31" if movie else "",
        genres=("Action",) if movie else ("Drama",),
        tags=("favorite",),
        original_language=NotificationLanguage(1, "English"),
        original_country="US",
    )
    items = (
        ()
        if movie
        else (
            NotificationItem(
                101,
                "Pilot",
                1,
                1,
                1,
                {"tvdb": "349232"},
                overview="Walter White starts cooking.",
                air_date="2008-01-20",
                air_date_utc=datetime(2008, 1, 21, 2, tzinfo=UTC),
            ),
        )
    )
    name = "The.Matrix.1999.1080p.BluRay.x264-GROUP" if movie else "Breaking.Bad.S01E01.720p-GROUP"
    destination = (
        "/movies/The Matrix (1999)/The Matrix (1999).mkv"
        if movie
        else "/tv/Breaking Bad/Season 01/Breaking Bad - S01E01.mkv"
    )
    return NotificationEvent(
        "download.imported",
        datetime(2026, 8, 23, 12, 30, tzinfo=UTC),
        ImportNotificationPayload(
            "Solarr",
            "http://solarr:8989",
            subject,
            items,
            NotificationFile(
                201,
                destination.rsplit("/", 1)[1],
                destination,
                f"/downloads/{name}.mkv",
                "Bluray-1080p" if movie else "HDTV-720p",
                1,
                "GROUP",
                name,
                8_000_000_000 if movie else 1_500_000_000,
                datetime(2026, 8, 23, 12, 29, tzinfo=UTC),
                (NotificationLanguage(1, "English"),),
            ),
            NotificationRelease(name, "NZBgeek", 8_100_000_000 if movie else 1_600_000_000),
            NotificationDownload("SABnzbd", "Usenet", "nzo-controlled-id"),
            True,
            (NotificationCustomFormat(1, "Release Group"),),
            10,
        ),
    )


def _audiobook_event(*, year: int = 1965) -> NotificationEvent:
    folder = "/books/Frank Herbert/Dune"
    parts = (f"{folder}/01 - Dune.mp3", f"{folder}/02 - Dune.mp3")
    return NotificationEvent(
        "download.imported",
        datetime(2026, 8, 23, 12, 30, tzinfo=UTC),
        ImportNotificationPayload(
            "Solarr",
            "",
            NotificationSubject(
                NotificationSubjectKind.AUDIOBOOK,
                0,
                "Dune",
                year,
                folder,
                {"audible": "com:B002V1OF70"},
                key="b1",
                authors=("Frank Herbert",),
                narrators=("Scott Brick",),
            ),
            (),
            NotificationFile(
                7,
                "Frank Herbert/Dune",
                folder,
                "/downloads/Dune/01.mp3",
                "MP3 Standard",
                1,
                "",
                "Dune by Frank Herbert [MP3]",
                600,
                datetime(2026, 8, 23, 12, 29, tzinfo=UTC),
                files=parts,
            ),
            NotificationRelease("Dune by Frank Herbert [MP3]", "NZBgeek", 700),
            NotificationDownload("SABnzbd", "Usenet", "nzo-controlled-id"),
            False,
        ),
    )


def _with_files(event: NotificationEvent) -> NotificationEvent:
    payload = event.payload
    assert isinstance(payload, ImportNotificationPayload)
    file = replace(payload.file, files=(payload.file.path,))
    return replace(event, payload=replace(payload, file=file))


@pytest.mark.parametrize(
    ("event", "body"),
    (
        (
            _audiobook_event(),
            {
                "eventType": "import",
                "kind": "audiobook",
                "title": "Dune",
                "authors": ["Frank Herbert"],
                "narrators": ["Scott Brick"],
                "year": 1965,
                "path": "/books/Frank Herbert/Dune",
                "files": [
                    "/books/Frank Herbert/Dune/01 - Dune.mp3",
                    "/books/Frank Herbert/Dune/02 - Dune.mp3",
                ],
                "quality": "MP3 Standard",
                "release": "Dune by Frank Herbert [MP3]",
                "indexer": "NZBgeek",
                "downloadClient": "SABnzbd",
                "isUpgrade": False,
            },
        ),
        (
            _with_files(_event("radarr")),
            {
                "eventType": "import",
                "kind": "movie",
                "title": "The Matrix",
                "authors": [],
                "narrators": [],
                "year": 1999,
                "path": "/movies/The Matrix (1999)",
                "files": ["/movies/The Matrix (1999)/The Matrix (1999).mkv"],
                "quality": "Bluray-1080p",
                "release": "The.Matrix.1999.1080p.BluRay.x264-GROUP",
                "indexer": "NZBgeek",
                "downloadClient": "SABnzbd",
                "isUpgrade": True,
            },
        ),
        (
            _event("sonarr"),
            {
                "eventType": "import",
                "kind": "series",
                "title": "Breaking Bad",
                "authors": [],
                "narrators": [],
                "year": 2008,
                "path": "/tv/Breaking Bad",
                "files": [],
                "quality": "HDTV-720p",
                "release": "Breaking.Bad.S01E01.720p-GROUP",
                "indexer": "NZBgeek",
                "downloadClient": "SABnzbd",
                "isUpgrade": True,
            },
        ),
    ),
    ids=("audiobook", "movie", "series"),
)
def test_solarr_webhook_posts_every_kind(
    webhook_server: str, event: NotificationEvent, body: dict[str, object]
) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.webhook", 1, {"url": webhook_server, "surface": "solarr"}
    )

    adapter.notify(event)

    assert _WebhookHandler.bodies == [body]


def test_solarr_webhook_says_null_for_an_unknown_year(webhook_server: str) -> None:
    adapter, _ = _registry().activate(
        "org.solarr.webhook", 1, {"url": webhook_server, "surface": "solarr"}
    )

    adapter.notify(_audiobook_event(year=0))

    [body] = _WebhookHandler.bodies
    assert isinstance(body, dict) and body["year"] is None


@pytest.mark.parametrize("surface", ("sonarr", "radarr"))
def test_sonarr_and_radarr_webhooks_never_send_audiobooks(
    tmp_path: Path, webhook_server: str, surface: str, caplog: pytest.LogCaptureFixture
) -> None:
    with _service(tmp_path, _registry()) as service:
        service.add(_instance("webhook", {"url": webhook_server, "surface": surface}))

        with caplog.at_level(logging.WARNING):
            assert service.broadcast(_audiobook_event()) == ("webhook",)

    assert _WebhookHandler.bodies == []
    assert caplog.records == []


def test_a_notifier_without_the_capability_never_sees_a_book(
    tmp_path: Path, webhook_server: str
) -> None:
    _RecordingNotifier.seen.clear()
    registry = discover_notifiers(
        (
            entry_point("webhook", "solarr.compat.webhook:definition", "solarr.notifiers"),
            entry_point(
                "recording",
                "tests.test_notifier_conformance:recording_definition",
                "solarr.notifiers",
            ),
        )
    )
    with _service(tmp_path, registry) as service:
        service.add(_instance("webhook", {"url": webhook_server, "surface": "solarr"}))
        service.add(PluginInstance(None, "old", "Old", "example.recording.notifier", 1, {}))

        assert service.broadcast(_audiobook_event()) == ("webhook",)
        assert _RecordingNotifier.seen == []
        assert service.broadcast(_event("radarr")) == ("webhook", "old")
    assert len(_RecordingNotifier.seen) == 1


def test_the_webhook_is_offered_while_audiobooks_are_off() -> None:
    # The web app offers no plugin whose capabilities name only kinds that are
    # off, so naming audiobooks means naming the others too.
    [manifest] = _registry().manifests

    assert {"movie", "series", "audiobook"} <= manifest.capabilities


def test_subject_rules_per_kind() -> None:
    def subject(
        kind: NotificationSubjectKind, ident: int, year: int, key: str = ""
    ) -> NotificationSubject:
        return NotificationSubject(kind, ident, "Title", year, "/path", {}, key=key)

    for kind in (NotificationSubjectKind.MOVIE, NotificationSubjectKind.SERIES):
        subject(kind, 1, 2000)
        for ident, year in ((0, 2000), (1, 0)):
            with pytest.raises(ValueError, match="must be positive"):
                subject(kind, ident, year)
    subject(NotificationSubjectKind.AUDIOBOOK, 0, 0, "b1")
    with pytest.raises(ValueError, match="key"):
        subject(NotificationSubjectKind.AUDIOBOOK, 0, 0)
    for ident, year in ((-1, 0), (0, -1)):
        with pytest.raises(ValueError, match="negative"):
            subject(NotificationSubjectKind.AUDIOBOOK, ident, year, "b1")

    payload = _audiobook_event().payload
    assert isinstance(payload, ImportNotificationPayload)
    item = NotificationItem(1, "Chapter", 1, 0, 1, {})
    with pytest.raises(ValueError, match="cannot contain"):
        replace(payload, items=(item,))


@pytest.mark.parametrize("surface", ("sonarr", "radarr"))
def test_webhook_maps_neutral_import_to_exact_arr_payload(
    webhook_server: str, surface: str
) -> None:
    registry = _registry()
    adapter, normalized = registry.activate(
        "org.solarr.webhook",
        1,
        {
            "url": webhook_server,
            "surface": surface,
            "secret": "controlled-secret",
            "header": "X-Controlled-Secret",
        },
    )

    assert adapter.probe().ok
    adapter.notify(_event(surface))

    assert normalized["secret"] == "controlled-secret"
    assert [manifest.plugin_id for manifest in registry.manifests] == ["org.solarr.webhook"]
    assert registry.redact(
        "org.solarr.webhook",
        {"url": webhook_server, "surface": surface, "secret": "controlled-secret"},
    ) == {"url": webhook_server, "surface": surface, "secret": "********"}
    assert _WebhookHandler.secrets == ["controlled-secret"]
    fixture = Path(__file__).parent / "fixtures" / "notifiers" / f"{surface}_download.json"
    assert _WebhookHandler.bodies == [json.loads(fixture.read_text())]


def test_webhook_secret_notification_refuses_cross_origin_redirect_but_probe_follows() -> None:
    _RedirectedWebhookHandler.requests = []
    with serve(_RedirectedWebhookHandler) as target_url:
        _RedirectingWebhookHandler.target_url = target_url
        with serve(_RedirectingWebhookHandler) as source_url:
            adapter, _ = _registry().activate(
                "org.solarr.webhook",
                1,
                {
                    "url": source_url,
                    "surface": "radarr",
                    "secret": "controlled-secret",
                    "header": "X-Controlled-Secret",
                },
            )

            assert adapter.probe().ok
            with pytest.raises(ValueError, match="cross-origin"):
                adapter.notify(_event("radarr"))

    # The probe followed the redirect without the secret. Which method urllib
    # follows a HEAD with is the stdlib's: GET before Python 3.14, HEAD since.
    assert _RedirectedWebhookHandler.requests == [
        ("HEAD" if sys.version_info >= (3, 14) else "GET", "")
    ]


def test_webhook_without_secret_preserves_cross_origin_notification_redirect() -> None:
    _RedirectedWebhookHandler.requests = []
    with serve(_RedirectedWebhookHandler) as target_url:
        _RedirectingWebhookHandler.target_url = target_url
        with serve(_RedirectingWebhookHandler) as source_url:
            adapter, _ = _registry().activate(
                "org.solarr.webhook",
                1,
                {"url": source_url, "surface": "radarr"},
            )

            adapter.notify(_event("radarr"))

    assert _RedirectedWebhookHandler.requests == [("GET", "")]


def test_webhook_rejects_non_http_urls_and_header_without_secret() -> None:
    registry = _registry()
    with pytest.raises(ConfigurationError, match="webhook URL must be an absolute HTTP URL"):
        registry.activate(
            "org.solarr.webhook", 1, {"url": "file:///etc/passwd", "surface": "sonarr"}
        )
    with pytest.raises(ConfigurationError, match="webhook header requires a secret"):
        registry.activate(
            "org.solarr.webhook",
            1,
            {
                "url": "https://example.invalid/hook",
                "surface": "sonarr",
                "header": "X-Secret",
            },
        )
    with pytest.raises(
        ConfigurationError, match="webhook surface must be sonarr, radarr or solarr"
    ):
        registry.activate(
            "org.solarr.webhook",
            1,
            {"url": "https://example.invalid/hook", "surface": "lidarr"},
        )
    with pytest.raises(ConfigurationError, match="surface"):
        registry.activate("org.solarr.webhook", 1, {"url": "https://example.invalid/hook"})


class _FailingNotifier:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._secret = configuration["secret"]

    def probe(self) -> ProbeResult:
        raise RuntimeError(self._secret)

    def notify(self, event: NotificationEvent) -> None:
        del event
        raise RuntimeError(self._secret)


def _failing_factory(configuration: Mapping[str, str]) -> Notifier:
    return _FailingNotifier(configuration)


failing_definition = NotifierDefinition(
    PluginManifest(
        "example.failing.notifier",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "notify"}),
        (ConfigField("secret", secret=True),),
        kind=NOTIFIER_KIND,
    ),
    _failing_factory,
)


class _RecordingNotifier:
    """A notifier written before audiobooks: it names no kind it takes."""

    seen: ClassVar[list[NotificationEvent]] = []

    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ok")

    def notify(self, event: NotificationEvent) -> None:
        self.seen.append(event)


def _recording_factory(configuration: Mapping[str, str]) -> Notifier:
    return _RecordingNotifier(configuration)


recording_definition = NotifierDefinition(
    PluginManifest(
        "example.recording.notifier",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "notify"}),
        (),
        kind=NOTIFIER_KIND,
    ),
    _recording_factory,
)


@contextmanager
def _service(tmp_path: Path, registry: PluginRegistry[Notifier]) -> Generator[NotifierService]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    service = NotifierService(
        registry,
        PluginInstanceStore(engine, kind=NOTIFIER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    try:
        yield service
    finally:
        service.shutdown()
        engine.dispose()


def _instance(key: str, configuration: dict[str, str]) -> PluginInstance:
    return PluginInstance(None, key, key, "org.solarr.webhook", 1, configuration)


def test_lifecycle_broadcast_and_failure_containment(
    tmp_path: Path, webhook_server: str, caplog: pytest.LogCaptureFixture
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    registry = discover_notifiers(
        (
            entry_point("webhook", "solarr.compat.webhook:definition", "solarr.notifiers"),
            entry_point(
                "failing",
                "tests.test_notifier_conformance:failing_definition",
                "solarr.notifiers",
            ),
        )
    )
    service = NotifierService(
        registry,
        PluginInstanceStore(engine, kind=NOTIFIER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    service.add(
        PluginInstance(
            None,
            "webhook",
            "Webhook",
            "org.solarr.webhook",
            1,
            {"url": webhook_server, "surface": "radarr"},
        )
    )

    configuration = {"secret": "controlled-secret"}
    probe = service.test("example.failing.notifier", 1, configuration)
    assert not probe.ok
    # The probe says why, with the secret it echoed removed.
    assert probe.message == "notifier probe failed: RuntimeError: ********"
    service.add(
        PluginInstance(
            None,
            "failing",
            "Failing",
            "example.failing.notifier",
            1,
            configuration,
        )
    )

    with caplog.at_level(logging.WARNING, logger="solarr.plugins.notifications"):
        assert service.broadcast(_event("radarr")) == ("webhook",)
    # The failed notifier is named in the line itself.
    assert [record.getMessage() for record in caplog.records] == [
        "notifier 'Failing' notification delivery failed: RuntimeError: ********"
    ]
    assert len(_WebhookHandler.bodies) == 1
    with pytest.raises(ActivationError, match="notification delivery failed") as caught:
        service.send("failing", _event("radarr"))
    assert "controlled-secret" not in str(caught.value)
    service.shutdown()
    engine.dispose()
