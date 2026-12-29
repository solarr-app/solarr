"""Values and structural interface for outbound notification plugins."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from .common import NOTIFIER_KIND, ConfigurationUpgrade, PluginManifest, ProbeResult, non_blank


class NotificationSubjectKind(StrEnum):
    MOVIE = "movie"
    SERIES = "series"
    #: A notifier is sent a kind other than the two above only when its
    #: manifest capabilities name the kind's value.
    AUDIOBOOK = "audiobook"


@dataclass(frozen=True, slots=True)
class NotificationLanguage:
    """Provider-neutral language identity used by imported subjects and files."""

    id: int
    name: str

    def __post_init__(self) -> None:
        non_blank(self.name, "notification language name")


@dataclass(frozen=True, slots=True)
class NotificationSubject:
    """The movie, series or audiobook owning an imported file.

    An audiobook has no numeric id, so ``id`` is 0 and ``key`` identifies it;
    ``year`` is 0 when unknown. The other kinds require both to be positive.
    """

    kind: NotificationSubjectKind
    id: int
    title: str
    year: int
    path: str
    identifiers: Mapping[str, str]
    title_slug: str = ""
    overview: str = ""
    release_date: str = ""
    genres: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    series_type: str = "standard"
    original_language: NotificationLanguage | None = None
    original_country: str = ""
    key: str = ""
    authors: tuple[str, ...] = ()
    narrators: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        non_blank(self.title, "notification subject title")
        non_blank(self.path, "notification subject path")
        if self.kind is NotificationSubjectKind.AUDIOBOOK:
            non_blank(self.key, "notification subject key")
            if self.id < 0 or self.year < 0:
                raise ValueError("notification subject id and year cannot be negative")
        elif self.id < 1 or self.year < 1:
            raise ValueError("notification subject id and year must be positive")


@dataclass(frozen=True, slots=True)
class NotificationItem:
    """One imported episode; movie imports have no item collection."""

    id: int
    title: str
    subject_id: int
    season_number: int
    number: int
    identifiers: Mapping[str, str]
    overview: str = ""
    air_date: str = ""
    air_date_utc: datetime | None = None
    finale_type: str | None = None

    def __post_init__(self) -> None:
        non_blank(self.title, "notification item title")
        if self.id < 1 or self.subject_id < 1:
            raise ValueError("notification item ids must be positive")
        if self.season_number < 0 or self.number < 0:
            raise ValueError("notification item numbers cannot be negative")
        if self.air_date_utc is not None and (
            self.air_date_utc.tzinfo is None or self.air_date_utc.utcoffset() is None
        ):
            raise ValueError("notification item air time must include a timezone")


@dataclass(frozen=True, slots=True)
class NotificationFile:
    """The durable imported file, including its pre-import source path.

    ``files`` is every placed path in order. A file of several parts has the
    folder that holds them as ``path``.
    """

    id: int
    relative_path: str
    path: str
    source_path: str
    quality: str
    quality_version: int
    release_group: str
    scene_name: str
    size: int
    date_added: datetime
    languages: tuple[NotificationLanguage, ...] = ()
    indexer_flags: tuple[str, ...] = ()
    files: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        non_blank(self.relative_path, "notification file relative path")
        non_blank(self.path, "notification file path")
        non_blank(self.source_path, "notification file source path")
        non_blank(self.quality, "notification file quality")
        if self.id < 1 or self.quality_version < 1 or self.size < 0:
            raise ValueError("notification file values are out of range")
        if self.date_added.tzinfo is None or self.date_added.utcoffset() is None:
            raise ValueError("notification file date must include a timezone")


@dataclass(frozen=True, slots=True)
class NotificationRelease:
    """Provider-neutral release facts retained from acquisition."""

    title: str
    indexer: str
    size: int
    indexer_flags: tuple[str, ...] = ()
    release_type: str = ""

    def __post_init__(self) -> None:
        non_blank(self.title, "notification release title")
        non_blank(self.indexer, "notification release indexer")
        if self.size < 0:
            raise ValueError("notification release size cannot be negative")


@dataclass(frozen=True, slots=True)
class NotificationDownload:
    """Opaque identity of the client transfer that produced the import."""

    client: str
    client_type: str
    id: str

    def __post_init__(self) -> None:
        non_blank(self.client, "notification download client")
        non_blank(self.client_type, "notification download client type")
        non_blank(self.id, "notification download id")


@dataclass(frozen=True, slots=True)
class NotificationCustomFormat:
    id: int
    name: str

    def __post_init__(self) -> None:
        non_blank(self.name, "notification custom format name")
        if self.id < 1:
            raise ValueError("notification custom format id must be positive")


@dataclass(frozen=True, slots=True)
class ImportNotificationPayload:
    """Neutral import event mapped by adapters into provider-specific payloads.

    ``subject`` is the owning movie, series or audiobook, ``items`` carries
    episodes for series imports, and ``file``, ``release``, and ``download`` retain the
    imported file plus its acquisition provenance.
    """

    instance_name: str
    application_url: str
    subject: NotificationSubject
    items: tuple[NotificationItem, ...]
    file: NotificationFile
    release: NotificationRelease
    download: NotificationDownload
    is_upgrade: bool
    custom_formats: tuple[NotificationCustomFormat, ...] = ()
    custom_format_score: int = 0

    def __post_init__(self) -> None:
        non_blank(self.instance_name, "notification instance name")
        if self.subject.kind is NotificationSubjectKind.MOVIE and self.items:
            raise ValueError("movie import notifications cannot contain episodes")
        if self.subject.kind is NotificationSubjectKind.AUDIOBOOK and self.items:
            raise ValueError("audiobook import notifications cannot contain items")
        if self.subject.kind is NotificationSubjectKind.SERIES and not self.items:
            raise ValueError("series import notifications require at least one episode")
        if any(item.subject_id != self.subject.id for item in self.items):
            raise ValueError("notification items must belong to the subject")


@dataclass(frozen=True, slots=True)
class NotificationEvent:
    """One provider-neutral host event delivered to an outbound integration."""

    event_type: str
    occurred_at: datetime
    payload: object

    def __post_init__(self) -> None:
        non_blank(self.event_type, "notification event type")
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("notification event time must include a timezone")


class Notifier(Protocol):
    """The complete Notifier contract."""

    def probe(self) -> ProbeResult: ...

    def notify(self, event: NotificationEvent) -> None: ...


class NotifierFactory(Protocol):
    """Build an adapter from its normalized configuration.

    Raise ``ValueError`` to refuse a setting: its message is shown to the
    person configuring the plugin, with secret values redacted, so state what
    is wrong without repeating the value. Any other exception is reported only
    as a generic activation failure.
    """

    def __call__(self, configuration: Mapping[str, str], /) -> Notifier: ...


@dataclass(frozen=True, slots=True)
class NotifierDefinition:
    manifest: PluginManifest
    factory: NotifierFactory
    upgrade_configuration: ConfigurationUpgrade | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if self.manifest.kind != NOTIFIER_KIND:
            raise ValueError(f"Notifier definitions require a manifest of kind {NOTIFIER_KIND!r}")
