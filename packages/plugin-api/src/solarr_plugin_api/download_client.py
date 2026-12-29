"""Values and the structural interface for the DownloadClient plugin kind."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, runtime_checkable

from .common import (
    DOWNLOAD_CLIENT_KIND,
    ConfigurationUpgrade,
    PluginManifest,
    ProbeResult,
    non_blank,
)
from .indexer import Release


@dataclass(frozen=True, slots=True)
class DownloadRequest:
    """One transfer to start: the release plus an optional client-side label."""

    release: Release
    category: str = ""


@dataclass(frozen=True, slots=True)
class DownloadHandle:
    """Client-native identity of one transfer, opaque to the host."""

    id: str

    def __post_init__(self) -> None:
        non_blank(self.id, "download handle id")


class DownloadState(StrEnum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class DownloadTelemetry:
    """Optional client-reported transfer measurements and detail."""

    name: str | None = None
    progress: float | None = None
    total_bytes: int | None = None
    remaining_bytes: int | None = None
    download_speed: int | None = None
    upload_speed: int | None = None
    eta_seconds: int | None = None
    seeds: int | None = None
    peers: int | None = None
    ratio: float | None = None
    tracker_hosts: tuple[str, ...] = ()
    file_names: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DownloadStatus:
    """Progress of one transfer.

    ``files`` are absolute paths in the download client's own filesystem view
    and are meaningful only when ``state is DownloadState.COMPLETED``. A link
    among them is named as itself, also when its target is missing, and the
    files in a linked folder are not listed: the host never follows a link, and
    holds or notes a download that has one.
    ``stalled`` says the transfer cannot progress for lack of sources (no
    connections, or magnet metadata unresolved); it qualifies a queued or
    downloading transfer and never changes ``state`` (ADR-0064).

    ``seed_goal_met`` says whether the client is finished with a completed
    transfer, by the client's own limits: a torrent the client stopped at its
    share limit, or a Usenet job that completed. ``None`` means the client cannot
    tell, or the transfer has not completed; the host then never removes it
    without being asked (ADR-0071).

    ``missing`` says the client does not list the transfer at all, with
    ``state`` FAILED. A client may not list one for a while (qBittorrent loading
    its torrents after a restart, a Usenet job moving from queue to history),
    so the host waits before treating it as failed.
    """

    handle: DownloadHandle
    state: DownloadState
    message: str = ""
    files: tuple[str, ...] = ()
    telemetry: DownloadTelemetry | None = None
    stalled: bool = False
    seed_goal_met: bool | None = None
    missing: bool = False


class ReleaseFetchError(RuntimeError):
    """``add`` failed because of the release's own file, and the client took nothing.

    Raise it only when the fault is the release's: its download link failed or did
    not answer, or what it returned is no usable torrent or NZB. The host then
    blames the release rather than the client, and tries the next acceptable one.
    Raise anything else for a fault of the client. State the reason without the download
    link, which can carry credentials (additive, contract version 1).
    """


class DownloadClient(Protocol):
    """The complete DownloadClient contract.

    ``add`` may raise ``ReleaseFetchError`` when an adapter fetches the release
    itself and that fails.
    """

    def probe(self) -> ProbeResult: ...

    def add(self, request: DownloadRequest) -> DownloadHandle: ...

    def status(self, handle: DownloadHandle) -> DownloadStatus: ...

    def remove(self, handle: DownloadHandle, *, delete_data: bool) -> None: ...


@runtime_checkable
class DeadlineAwareDownloadClient(Protocol):
    """Optional capability required for host-owned automatic transfers."""

    def add_with_timeout(self, request: DownloadRequest, timeout: float) -> DownloadHandle: ...


@runtime_checkable
class DownloadClientInspection(Protocol):
    """Optional richer status lookup for interactive client inspection."""

    def inspect(self, handle: DownloadHandle) -> DownloadStatus: ...


@runtime_checkable
class DownloadClientListing(Protocol):
    """Optional capability: every transfer in this client's own category (ADR-0071).

    The category is the adapter's configuration, which the host never reads, so
    only the adapter can say which transfers are its own. Answer ``None`` when
    nothing scopes them, such as no category configured: the host may remove what
    it lists, and must never be handed another application's transfers.

    ``files`` may be left empty to keep a listing to one request; the host asks
    ``status`` for the files of a transfer it acts on. ``seed_goal_met`` should be
    filled in, since the host reads it from the listing.
    """

    def transfers(self) -> tuple[DownloadStatus, ...] | None: ...


class DownloadClientFactory(Protocol):
    """Build an adapter from its normalized configuration.

    Raise ``ValueError`` to refuse a setting: its message is shown to the
    person configuring the plugin, with secret values redacted, so state what
    is wrong without repeating the value. Any other exception is reported only
    as a generic activation failure.
    """

    def __call__(self, configuration: Mapping[str, str], /) -> DownloadClient: ...


@dataclass(frozen=True, slots=True)
class DownloadClientDefinition:
    manifest: PluginManifest
    factory: DownloadClientFactory
    upgrade_configuration: ConfigurationUpgrade | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if self.manifest.kind != DOWNLOAD_CLIENT_KIND:
            raise ValueError(
                f"DownloadClient definitions require a manifest of kind {DOWNLOAD_CLIENT_KIND!r}"
            )
