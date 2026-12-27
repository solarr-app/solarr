"""Forgetting files deleted outside Solarr, and unmonitoring their items (ADR-0078)."""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import override

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from solarr.api import create_app
from solarr.catalog_refresh import CatalogRefreshService
from solarr.events import EventBus, ItemFileChanged
from solarr.files import ItemFile
from solarr.host import WriteCoordinator
from solarr.library import LibraryDetailService
from solarr.library_writes import LibraryWriteService, item_key_from_external_ids
from solarr.media import LibraryTarget, MediaItem, MovieEdition
from solarr.media.presentation import TargetPresentation
from solarr.missing_files import MissingFileScan, UnmonitorDeletedSettings
from solarr.quality import DEFAULT_PROFILE
from solarr.storage import (
    HostSettingsStore,
    ItemFileStore,
    ItemMonitoringStore,
    LibraryStore,
    QualityProfileStore,
    RootFolder,
    RootFolderStore,
    TargetDetailStore,
    TargetMetadataStore,
    create_library_engine,
    migrate,
)
from solarr.upgrades import ItemFileService
from solarr_parser import Revision
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataResult,
)

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)


def _key(tvdb: int) -> str:
    return item_key_from_external_ids((MetadataIdentifier("tvdb", str(tvdb)),))


_SERIES = MetadataResult(
    MetadataKind.SERIES,
    "Show Name",
    (MetadataIdentifier("tvdb", "123"),),
    episodes=tuple(
        EpisodeMetadata(MetadataIdentifier("tvdb", str(n)), 1, n, "", date(2020, 1, n))
        for n in (1, 2)
    ),
)
_MOVIE = MetadataResult(MetadataKind.MOVIE, "Film", (MetadataIdentifier("tmdb", "78"),), year=2001)


@dataclass
class Providers:
    answers: dict[MetadataKind, MetadataResult] = field(
        default_factory=lambda: {MetadataKind.SERIES: _SERIES, MetadataKind.MOVIE: _MOVIE}
    )

    def capable_keys(self, required: frozenset[str]) -> tuple[str, ...]:
        return ("tvdb",)

    def lookup(self, key: str, request: MetadataLookup) -> MetadataResult | None:
        return self.answers[request.kind]


@dataclass
class Host:
    engine: Engine
    media: Path
    writes: LibraryWriteService
    files: ItemFileService | _ImportedMeanwhile
    settings: UnmonitorDeletedSettings
    service: CatalogRefreshService
    changed: list[ItemFileChanged]
    organizing: list[LibraryTarget]

    def flags(self, target: LibraryTarget) -> dict[str, bool]:
        return {
            state.item_key: state.monitored
            for state in ItemMonitoringStore(self.engine).list(target)
        }

    def target_monitored(self, target: LibraryTarget) -> bool:
        details = TargetDetailStore(self.engine).get(target)
        assert details is not None
        return details.monitored

    def recorded(self, target: LibraryTarget) -> dict[str, str]:
        return {item_file.item_key: item_file.path for item_file in self.files.list(target)}

    def add_file(self, target: LibraryTarget, item_key: str, name: str) -> Path:
        path = self.media / target.key / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"video")
        self.files.record(ItemFile(None, target, item_key, str(path), "hdtv-720p", Revision()))
        return path


def _host(
    tmp_path: Path,
    wrap: Callable[[ItemFileService], _ImportedMeanwhile] | None = None,
    writes_for: Callable[[Path], WriteCoordinator] | None = None,
) -> Host:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    media = tmp_path / "media"
    media.mkdir()
    RootFolderStore(engine).add(RootFolder(None, str(media)))
    QualityProfileStore(engine).add(DEFAULT_PROFILE)
    bus = EventBus()
    changed: list[ItemFileChanged] = []
    bus.subscribe(ItemFileChanged, changed.append)
    coordinator = WriteCoordinator()
    writes = LibraryWriteService(engine, coordinator, bus)
    inner = ItemFileService(ItemFileStore(engine), coordinator, bus)
    service_files = inner if wrap is None else wrap(inner)
    details = LibraryDetailService(
        TargetDetailStore(engine), ItemMonitoringStore(engine), coordinator, bus
    )
    library = LibraryStore(engine=engine)
    settings = UnmonitorDeletedSettings(HostSettingsStore(engine))
    organizing: list[LibraryTarget] = []
    roots = RootFolderStore(engine)

    def module_for(target: LibraryTarget) -> object:
        if target.owner == "tv":
            return library.tv_module("tv")
        return library.movie_module("movie")

    scan = MissingFileScan(
        service_files,
        details,
        roots.get,
        lambda: tuple(organizing),
        tuple,
        module_for,
        settings,
        coordinator if writes_for is None else writes_for(media),
    )

    def presentations() -> tuple[TargetPresentation, ...]:
        return (
            *library.tv_module("tv").presentations(),
            *library.movie_module("movie").presentations(),
        )

    service = CatalogRefreshService(
        {"movie": writes.refresh_movie, "tv": writes.refresh_series},
        presentations,
        Providers(),
        TargetMetadataStore(engine),
        clock=lambda: NOW,
        rescan=scan.scan,
    )
    return Host(engine, media, writes, service_files, settings, service, changed, organizing)


def _series(host: Host) -> LibraryTarget:
    return host.writes.add_series(
        _SERIES,
        owner="tv",
        provider_instance_key="tvdb",
        refreshed=NOW - timedelta(days=1),
        root_folder_key=str(host.media),
        profile_key=DEFAULT_PROFILE.key,
        path=str(host.media / "show"),
    ).target


def _movie(host: Host) -> LibraryTarget:
    return host.writes.add_movie(
        _MOVIE,
        owner="movie",
        provider_instance_key="tvdb",
        refreshed=NOW - timedelta(days=1),
        root_folder_key=str(host.media),
        profile_key=DEFAULT_PROFILE.key,
        path=str(host.media / "film"),
    ).target


def test_a_refresh_forgets_a_deleted_file_and_keeps_its_item_monitored_by_default(
    tmp_path: Path,
) -> None:
    host = _host(tmp_path)
    show = _series(host)
    gone = host.add_file(show, _key(1), "e1.mkv")
    kept = host.add_file(show, _key(2), "e2.mkv")
    host.changed.clear()
    gone.unlink()

    outcome = host.service.refresh_many([show])

    assert host.recorded(show) == {_key(2): str(kept)}
    assert host.changed == [ItemFileChanged(show, _key(1))]
    assert outcome["forgotten"] == 1
    assert str(outcome["summary"]).endswith(", 1 file no longer on disk")
    # Off, as upstream's default: the item reads as missing and stays wanted.
    assert host.flags(show) == {_key(1): True, _key(2): True}


def test_with_the_setting_on_the_episode_alone_stops_being_monitored(tmp_path: Path) -> None:
    host = _host(tmp_path)
    show = _series(host)
    host.add_file(show, _key(1), "e1.mkv").unlink()
    host.add_file(show, _key(2), "e2.mkv")
    host.settings.set_enabled(True)

    host.service.refresh(show)

    assert set(host.recorded(show)) == {_key(2)}
    assert host.flags(show) == {_key(1): False, _key(2): True}
    assert host.target_monitored(show)


def test_with_the_setting_on_a_deleted_movie_stops_being_monitored(tmp_path: Path) -> None:
    host = _host(tmp_path)
    film = _movie(host)
    (edition,) = LibraryStore(engine=host.engine).movie_record(film).editions
    host.add_file(film, edition.item.key, "film.mkv").unlink()
    host.settings.set_enabled(True)

    host.service.refresh(film)

    assert host.recorded(film) == {}
    # Radarr unmonitors the movie itself, which is its default edition.
    assert not host.target_monitored(film)


def test_an_independently_managed_edition_alone_stops_being_monitored(tmp_path: Path) -> None:
    host = _host(tmp_path)
    film = _movie(host)
    library = LibraryStore(engine=host.engine)
    (default,) = library.movie_record(film).editions
    module = library.movie_module("movie")
    cut = MovieEdition(MediaItem(film, "directors-cut"), ("Director's Cut",))

    change = module.lost_file_monitoring(film, frozenset({cut.item.key}))
    both = module.lost_file_monitoring(film, frozenset({cut.item.key, default.item.key}))

    assert (change.target, change.items) == (None, {"directors-cut": False})
    assert (both.target, both.items) == (False, {"directors-cut": False})


@pytest.mark.parametrize("state", ["missing", "empty"])
def test_a_missing_or_empty_root_folder_is_not_scanned(
    tmp_path: Path, state: str, caplog: pytest.LogCaptureFixture
) -> None:
    host = _host(tmp_path)
    show = _series(host)
    path = host.add_file(show, _key(1), "e1.mkv")
    path.unlink()
    path.parent.rmdir()
    if state == "missing":
        host.media.rmdir()
    host.settings.set_enabled(True)

    with caplog.at_level(logging.WARNING, logger="solarr.catalog_refresh"):
        outcome = host.service.refresh_many([show])

    # An unmounted drive looks like this: nothing is forgotten or unmonitored.
    assert set(host.recorded(show)) == {_key(1)}
    assert host.flags(show)[_key(1)] is True
    assert outcome["forgotten"] == 0
    warning = "1 title not looked at for deleted files: Show Name (its root folder"
    assert warning in caplog.text
    assert ("does not exist" if state == "missing" else "is empty") in caplog.text


def test_a_title_being_organized_is_not_scanned(tmp_path: Path) -> None:
    host = _host(tmp_path)
    show = _series(host)
    host.add_file(show, _key(1), "e1.mkv").unlink()
    host.add_file(show, _key(2), "e2.mkv")
    host.organizing.append(show)

    host.service.refresh_many([show])

    assert set(host.recorded(show)) == {_key(1), _key(2)}


def test_a_title_the_scheduled_pass_does_not_refresh_is_still_scanned(tmp_path: Path) -> None:
    """Upstream rescans a series whose refresh it skips."""

    host = _host(tmp_path)
    show = _series(host)
    host.service.refresh_many(scheduled=True)
    host.add_file(show, _key(1), "e1.mkv").unlink()
    host.add_file(show, _key(2), "e2.mkv")

    outcome = host.service.refresh_many(scheduled=True)

    assert (outcome["skipped"], outcome["forgotten"]) == (1, 1)
    assert set(host.recorded(show)) == {_key(2)}


class _ImportedMeanwhile:
    """An import records a new file for the item between the scan's read and its write."""

    def __init__(self, inner: ItemFileService) -> None:
        self._inner = inner
        self._replacement: list[ItemFile] = []

    def arm(self, item_file: ItemFile) -> None:
        """Recorded on the scan's first look under the write."""

        self._replacement.append(item_file)

    def list(self, target: LibraryTarget | None = None) -> Sequence[ItemFile]:
        return self._inner.list(target)

    def get(self, target: LibraryTarget, item_key: str) -> ItemFile | None:
        while self._replacement:
            self._inner.record(self._replacement.pop())
        return self._inner.get(target, item_key)

    def forget(self, target: LibraryTarget, item_key: str) -> None:
        self._inner.forget(target, item_key)

    def record(self, item_file: ItemFile) -> ItemFile:
        return self._inner.record(item_file)


def test_a_file_recorded_while_the_scan_ran_is_kept(tmp_path: Path) -> None:
    host = _host(tmp_path, _ImportedMeanwhile)
    files = host.files
    assert isinstance(files, _ImportedMeanwhile)
    show = _series(host)
    old = host.add_file(show, _key(1), "e1.mkv")
    old.unlink()
    new = old.parent / "e1.new.mkv"
    new.write_bytes(b"video")
    files.arm(ItemFile(None, show, _key(1), str(new), "hdtv-720p", Revision()))
    host.settings.set_enabled(True)

    outcome = host.service.refresh_many([show])

    assert host.recorded(show) == {_key(1): str(new)}
    assert host.flags(show)[_key(1)] is True
    assert outcome["forgotten"] == 0


def test_the_setting_is_read_and_saved_through_the_native_api(tmp_path: Path) -> None:
    headers = {"X-Api-Key": "api-secret"}
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        before = client.get("/api/v1/settings/unmonitor-deleted", headers=headers)
        saved = client.put(
            "/api/v1/settings/unmonitor-deleted", headers=headers, json={"enabled": True}
        )
        after = client.get("/api/v1/settings/unmonitor-deleted", headers=headers)

    assert before.json() == {"enabled": False}
    assert saved.json() == {"enabled": True}
    assert after.json() == {"enabled": True}


def test_a_file_whose_real_folder_is_gone_outside_the_root_is_kept(tmp_path: Path) -> None:
    """A title folder symlinked to a share that is not mounted: nothing was deleted."""

    host = _host(tmp_path)
    show = _series(host)
    share = tmp_path / "share" / "Show"
    share.mkdir(parents=True)
    (host.media / show.key).symlink_to(share)
    host.add_file(show, _key(1), "e1.mkv")
    (share / "e1.mkv").unlink()
    share.rmdir()
    host.settings.set_enabled(True)

    host.service.refresh_many([show])

    assert set(host.recorded(show)) == {_key(1)}
    assert host.flags(show)[_key(1)] is True


def test_a_file_deleted_outside_the_root_from_a_folder_still_there_is_forgotten(
    tmp_path: Path,
) -> None:
    host = _host(tmp_path)
    show = _series(host)
    share = tmp_path / "share" / "Show"
    share.mkdir(parents=True)
    (host.media / show.key).symlink_to(share)
    host.add_file(show, _key(1), "e1.mkv")
    (share / "e1.mkv").unlink()

    host.service.refresh_many([show])

    assert host.recorded(show) == {}


class _UnmountedWhileWaiting(WriteCoordinator):
    """The root folder's drive goes away while the scan waits for the host write."""

    def __init__(self, root: Path) -> None:
        super().__init__()
        self._root = root

    @override
    def run[ResultT](self, operation: Callable[[], ResultT]) -> ResultT:
        for child in self._root.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
        return super().run(operation)


def test_a_root_folder_unmounted_while_the_scan_waits_changes_nothing(tmp_path: Path) -> None:
    host = _host(tmp_path, writes_for=_UnmountedWhileWaiting)
    show = _series(host)
    host.add_file(show, _key(1), "e1.mkv").unlink()
    host.add_file(show, _key(2), "e2.mkv")

    outcome = host.service.refresh_many([show])

    assert set(host.recorded(show)) == {_key(1), _key(2)}
    assert outcome["forgotten"] == 0


def test_organization_starting_while_the_scan_waits_skips_forgetting(tmp_path: Path) -> None:
    """_forget() re-checks organizing() inside WriteCoordinator._lock."""

    host = _host(tmp_path)
    show = _series(host)
    host.add_file(show, _key(1), "e1.mkv").unlink()
    host.add_file(show, _key(2), "e2.mkv")
    host.settings.set_enabled(True)
    organizing: list[LibraryTarget] = []

    class _OrganizingWhileWaiting(WriteCoordinator):
        @override
        def run[ResultT](self, operation: Callable[[], ResultT]) -> ResultT:
            organizing.append(show)
            return super().run(operation)

    library = LibraryStore(engine=host.engine)
    details = LibraryDetailService(
        TargetDetailStore(host.engine),
        ItemMonitoringStore(host.engine),
        WriteCoordinator(),
        EventBus(),
    )
    scan = MissingFileScan(
        host.files,
        details,
        RootFolderStore(host.engine).get,
        lambda: tuple(organizing),
        tuple,
        lambda target: library.tv_module("tv") if target.owner == "tv" else None,
        host.settings,
        _OrganizingWhileWaiting(),
    )

    outcome = scan.scan(show)

    assert outcome.skipped == "its files are being organized"
    assert outcome.forgotten == ()
    assert set(host.recorded(show)) == {_key(1), _key(2)}
    assert host.flags(show)[_key(1)] is True
