"""Managed-file deletion boundaries and recoverable outcomes."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import Event, Thread

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event

import solarr.library.target_removal
from solarr.acquisition.upgrades import ItemFileService
from solarr.api.app import create_app
from solarr.files.records import ItemFile, ItemFilePart, header_of
from solarr.host import WriteCoordinator
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.library.target_removal import TargetRemovalService
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TvRecord,
)
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import QualityRegistry
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetails, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.formats import CustomFormatStore
from solarr.storage.quality import QualityProfileStore

MOVIE = LibraryTarget("movie", "film")
SERIES = LibraryTarget("tv", "show")
HEADERS = {"X-Api-Key": "api-secret"}


def _file(target: LibraryTarget, item: str, path: Path) -> ItemFile:
    return ItemFile(None, target, item, str(path), "hdtv-720p")


def _service(
    tmp_path: Path, owners: dict[str, Callable[[LibraryTarget], None]] | None = None
) -> tuple[TargetRemovalService, LibraryStore, ItemFileService, WriteCoordinator]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    writes = WriteCoordinator()
    library = LibraryStore(engine=engine)
    library.add_movie(
        MovieRecord(
            MOVIE,
            "Film",
            (),
            2026,
            (MovieEdition(MediaItem(MOVIE, "default"), is_default=True),),
        )
    )
    library.add_tv(
        TvRecord(
            SERIES,
            "Show",
            (),
            (
                EpisodeRecord(MediaItem(SERIES, "s01e01"), 1, 1),
                EpisodeRecord(MediaItem(SERIES, "s01e02"), 1, 2),
            ),
        )
    )
    root = tmp_path / "media"
    movie_path = root / "Film"
    series_path = root / "Show"
    movie_path.mkdir(parents=True)
    series_path.mkdir()
    roots = RootFolderService(RootFolderStore(engine), writes)
    roots.add(RootFolder(None, str(root)))
    details = LibraryDetailService(TargetDetailStore(engine), ItemMonitoringStore(engine), writes)
    details.record(TargetDetails(MOVIE, str(movie_path), root_folder=str(root)))
    details.record(TargetDetails(SERIES, str(series_path), root_folder=str(root)))
    files = ItemFileService(ItemFileStore(engine), writes)
    profiles = QualityProfileService(
        QualityRegistry(),
        QualityProfileStore(engine),
        writes,
        CustomFormatService(CustomFormatStore(engine), writes),
    )
    return (
        TargetRemovalService(
            profiles,
            files,
            details,
            roots,
            writes,
            {"movie": library.remove_movie, "tv": library.remove_tv} | (owners or {}),
        ),
        library,
        files,
        writes,
    )


def test_individual_file_removal_preserves_by_default_and_deletes_only_when_opted_in(
    tmp_path: Path,
) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    kept = tmp_path / "media" / "Show" / "episode-1.mkv"
    deleted = tmp_path / "media" / "Show" / "episode-2.mkv"
    kept.write_bytes(b"kept")
    deleted.write_bytes(b"deleted")
    files.record(_file(SERIES, "s01e01", kept))
    files.record(_file(SERIES, "s01e02", deleted))

    preserved = removals.remove_item_file(SERIES, "s01e01")
    removed = removals.remove_item_file(SERIES, "s01e02", delete_file=True)

    assert (preserved.status, preserved.record_removed, kept.read_bytes()) == (
        "preserved",
        True,
        b"kept",
    )
    assert (removed.status, removed.record_removed, deleted.exists()) == ("deleted", True, False)
    assert files.list(SERIES) == ()


@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses directory read permission")
def test_file_deletion_below_a_search_only_ancestor(tmp_path: Path) -> None:
    # Shared hosts mark a parent such as `/home10` `--x`: reachable, not listable.
    # Write stays on because the test database lives in the same directory.
    removals, _library, files, _writes = _service(tmp_path)
    episode = tmp_path / "media" / "Show" / "episode-1.mkv"
    episode.write_bytes(b"episode")
    files.record(_file(SERIES, "s01e01", episode))

    tmp_path.chmod(0o300)
    try:
        removed = removals.remove_item_file(SERIES, "s01e01", delete_file=True)
    finally:
        tmp_path.chmod(0o700)

    assert (removed.status, removed.record_removed, episode.exists()) == ("deleted", True, False)


def test_removal_finishes_before_a_waiting_import_replaces_the_same_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    removals, _library, files, writes = _service(tmp_path)
    media = tmp_path / "media" / "Film" / "film.mkv"
    media.write_bytes(b"old")
    files.record(_file(MOVIE, "default", media))
    deleting = Event()
    release_delete = Event()
    replacement_started = Event()
    replacement_finished = Event()
    errors: list[BaseException] = []
    original_unlink = os.unlink

    def controlled_unlink(path: str, *, dir_fd: int | None = None) -> None:
        deleting.set()
        if not release_delete.wait(60):
            raise TimeoutError("test did not release deletion")
        original_unlink(path, dir_fd=dir_fd)

    def remove() -> None:
        try:
            removals.remove_item_file(MOVIE, "default", delete_file=True)
        except Exception as error:  # noqa: BLE001 - captured from worker thread
            errors.append(error)

    def replace_file() -> None:
        replacement_started.set()
        try:

            def place_and_record() -> None:
                media.write_bytes(b"replacement")
                files.record(_file(MOVIE, "default", media))

            writes.run(place_and_record)
            replacement_finished.set()
        except Exception as error:  # noqa: BLE001 - captured from worker thread
            errors.append(error)

    monkeypatch.setattr(solarr.library.target_removal.os, "unlink", controlled_unlink)
    removal_thread = Thread(target=remove)
    replacement_thread = Thread(target=replace_file)
    removal_thread.start()
    assert deleting.wait(30)
    replacement_thread.start()
    assert replacement_started.wait(30)
    assert replacement_finished.wait(0.05) is False
    release_delete.set()
    removal_thread.join(30)
    replacement_thread.join(30)

    assert errors == []
    assert replacement_finished.is_set()
    assert media.read_bytes() == b"replacement"
    assert files.get(MOVIE, "default") is not None


def test_removal_waits_for_in_progress_import_placement_and_persistence(tmp_path: Path) -> None:
    removals, _library, files, writes = _service(tmp_path)
    media = tmp_path / "media" / "Film" / "film.mkv"
    placement_holds_lock = Event()
    release_placement = Event()
    removal_finished = Event()
    errors: list[BaseException] = []

    def place_and_record() -> None:
        def place() -> None:
            media.write_bytes(b"imported")
            files.record(_file(MOVIE, "default", media))
            placement_holds_lock.set()
            if not release_placement.wait(60):
                raise TimeoutError("test did not release placement")

        try:
            writes.run(place)
        except Exception as error:  # noqa: BLE001 - captured from worker thread
            errors.append(error)

    def remove() -> None:
        try:
            removals.remove_item_file(MOVIE, "default", delete_file=True)
            removal_finished.set()
        except Exception as error:  # noqa: BLE001 - captured from worker thread
            errors.append(error)

    placement_thread = Thread(target=place_and_record)
    removal_thread = Thread(target=remove)
    placement_thread.start()
    assert placement_holds_lock.wait(30)
    removal_thread.start()
    assert removal_finished.wait(0.05) is False
    release_placement.set()
    placement_thread.join(30)
    removal_thread.join(30)

    assert errors == []
    assert removal_finished.is_set()
    assert media.exists() is False
    assert files.get(MOVIE, "default") is None


def test_missing_file_is_reported_and_forgotten_without_removing_its_parent(
    tmp_path: Path,
) -> None:
    removals, library, files, _writes = _service(tmp_path)
    missing = tmp_path / "media" / "Show" / "gone.mkv"
    sibling = tmp_path / "media" / "Show" / "present.mkv"
    sibling.write_bytes(b"present")
    files.record(_file(SERIES, "s01e01", missing))
    files.record(_file(SERIES, "s01e02", sibling))

    outcome = removals.remove_item_file(SERIES, "s01e01", delete_file=True)

    assert (outcome.status, outcome.record_removed) == ("already_missing", True)
    assert library.tv_record(SERIES).title == "Show"
    assert files.get(SERIES, "s01e01") is None
    assert files.get(SERIES, "s01e02") is not None
    assert sibling.is_file()


@pytest.mark.parametrize("unsafe", ["outside", "file-symlink", "parent-symlink"])
def test_file_deletion_refuses_paths_and_symlinks_outside_the_managed_target(
    tmp_path: Path, unsafe: str
) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    outside = tmp_path / "outside.mkv"
    outside.write_bytes(b"outside")
    target = tmp_path / "media" / "Film"
    if unsafe == "outside":
        recorded = outside
    elif unsafe == "file-symlink":
        recorded = target / "linked.mkv"
        recorded.symlink_to(outside)
    else:
        linked = target / "linked"
        linked.symlink_to(tmp_path, target_is_directory=True)
        recorded = linked / "outside.mkv"
    files.record(_file(MOVIE, "default", recorded))

    outcome = removals.remove_item_file(MOVIE, "default", delete_file=True)

    assert outcome.status == "failed" and outcome.record_removed is False
    assert outcome.error is not None
    assert files.get(MOVIE, "default") is not None
    assert outside.read_bytes() == b"outside"


def test_configured_root_symlink_is_anchored_to_its_physical_directory(tmp_path: Path) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    configured = tmp_path / "media"
    physical = tmp_path / "physical-media"
    configured.rename(physical)
    configured.symlink_to(physical, target_is_directory=True)
    media = configured / "Film" / "film.mkv"
    media.write_bytes(b"movie")
    files.record(_file(MOVIE, "default", media))

    outcome = removals.remove_item_file(MOVIE, "default", delete_file=True)

    assert (outcome.status, outcome.record_removed) == ("deleted", True)
    assert (physical / "Film" / "film.mkv").exists() is False


def test_individual_removal_refuses_shared_paths_but_whole_target_allows_siblings(
    tmp_path: Path,
) -> None:
    removals, library, files, _writes = _service(tmp_path)
    shared = tmp_path / "media" / "Show" / "double.mkv"
    shared.write_bytes(b"two episodes")
    files.record(_file(SERIES, "s01e01", shared))
    files.record(_file(SERIES, "s01e02", shared))

    individual = removals.remove_item_file(SERIES, "s01e01", delete_file=True)
    whole = removals.remove_owned(SERIES, delete_files=True)

    assert individual.status == "failed"
    assert whole.removed is True
    assert [outcome.status for outcome in whole.files] == ["deleted", "already_missing"]
    assert shared.exists() is False
    with pytest.raises(LookupError):
        library.tv_record(SERIES)


def test_bulk_removal_keeps_failed_target_state_and_retries_without_redeleting_successes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    removals, library, files, _writes = _service(tmp_path)
    movie_file = tmp_path / "media" / "Film" / "film.mkv"
    series_file = tmp_path / "media" / "Show" / "show.mkv"
    movie_file.write_bytes(b"movie")
    series_file.write_bytes(b"series")
    files.record(_file(MOVIE, "default", movie_file))
    files.record(_file(SERIES, "s01e01", series_file))
    original_unlink = os.unlink
    refuse_movie = True

    def unlink(path: str, *, dir_fd: int | None = None) -> None:
        nonlocal refuse_movie
        if refuse_movie and path == movie_file.name:
            raise PermissionError("read-only library mount")
        original_unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr(solarr.library.target_removal.os, "unlink", unlink)
    first = removals.remove_many((MOVIE, SERIES), delete_files=True)

    assert [(outcome.target, outcome.removed) for outcome in first] == [
        (MOVIE, False),
        (SERIES, True),
    ]
    assert first[0].files[0].error == "read-only library mount"
    assert files.get(MOVIE, "default") is not None
    assert movie_file.is_file()
    assert library.movie_record(MOVIE).title == "Film"
    with pytest.raises(LookupError):
        library.tv_record(SERIES)

    refuse_movie = False
    retried = removals.remove_owned(MOVIE, delete_files=True)

    assert files.get(MOVIE, "default") is None
    assert movie_file.exists() is False
    assert retried.removed is True and retried.files[0].status == "deleted"
    with pytest.raises(LookupError):
        library.movie_record(MOVIE)


def test_whole_target_refuses_a_path_referenced_by_another_title(tmp_path: Path) -> None:
    removals, library, files, _writes = _service(tmp_path)
    shared = tmp_path / "media" / "Film" / "shared.mkv"
    shared.write_bytes(b"shared")
    files.record(_file(MOVIE, "default", shared))
    files.record(replace(_file(SERIES, "s01e01", shared), target=SERIES))

    outcome = removals.remove_owned(MOVIE, delete_files=True)

    assert outcome.removed is False and outcome.files[0].status == "failed"
    assert shared.is_file()
    assert library.movie_record(MOVIE).title == "Film"
    assert files.get(MOVIE, "default") is not None
    assert files.get(SERIES, "s01e01") is not None


def test_native_api_defaults_to_preservation_and_bulk_reports_physical_deletion(
    tmp_path: Path,
) -> None:
    root = tmp_path / "media"
    target_path = root / "Film"
    target_path.mkdir(parents=True)
    media = target_path / "film.mkv"
    media.write_bytes(b"movie")
    app = create_app(tmp_path / "api.db", "api-secret")

    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/root-folders",
                headers=HEADERS,
                json={"path": str(root)},
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/movies",
                headers=HEADERS,
                json={
                    "key": "film",
                    "title": "Film",
                    "details": {"path": str(target_path), "root_folder": str(root)},
                    "editions": [{"key": "default", "is_default": True}],
                },
            ).status_code
            == 200
        )
        runtime = app.state.runtime
        runtime.item_files.record(_file(MOVIE, "default", media))
        preserved = client.delete("/api/v1/item-files/movie/film/default", headers=HEADERS)
        runtime.item_files.record(_file(MOVIE, "default", media))
        removed = client.post(
            "/api/v1/library/remove",
            headers=HEADERS,
            json={"targets": ["movie/film"], "delete_files": True},
        )

    assert preserved.json() == {
        "item": "default",
        "path": str(media),
        "removed": True,
        "record_removed": True,
        "status": "preserved",
        "error": None,
        "parts": [{"path": str(media), "status": "preserved", "error": None}],
    }
    assert media.exists() is False
    assert removed.json()["removed"] == 1 and removed.json()["failed"] == 0
    assert removed.json()["outcomes"][0]["files"][0]["status"] == "deleted"


def test_target_removal_uses_path_lookup_instead_of_listing_the_whole_library(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Removing a series checks references via at_path(), never full list()."""

    removal, _library, files, _writes = _service(tmp_path)
    root = tmp_path / "media"
    first = root / "Show" / "s01e01.mkv"
    second = root / "Show" / "s01e02.mkv"
    film = root / "Film" / "film.mkv"
    first.write_bytes(b"ep1")
    second.write_bytes(b"ep2")
    film.write_bytes(b"movie")
    files.record(_file(SERIES, "s01e01", first))
    files.record(_file(SERIES, "s01e02", second))
    files.record(_file(MOVIE, "default", film))

    full_scans = 0
    path_lookups: list[str] = []
    real_list = ItemFileStore.list
    real_at_path = ItemFileStore.at_path

    def count_list(
        self: ItemFileStore, target: LibraryTarget | None = None, *, owner: str | None = None
    ) -> tuple[ItemFile, ...]:
        nonlocal full_scans
        if target is None and owner is None:
            full_scans += 1
        return real_list(self, target, owner=owner)

    def count_at_path(self: ItemFileStore, path: str) -> tuple[ItemFile, ...]:
        path_lookups.append(path)
        return real_at_path(self, path)

    # Positive control: a full-library list() is observed by this counter.
    monkeypatch.setattr(ItemFileStore, "list", count_list)
    monkeypatch.setattr(ItemFileStore, "at_path", count_at_path)
    assert len(files.list()) == 3
    assert full_scans == 1
    full_scans = 0

    outcome = removal.remove_owned(SERIES, delete_files=True)
    assert outcome.removed is True and outcome.error is None
    assert full_scans == 0
    assert set(path_lookups) == {str(first), str(second)}
    assert not first.exists() and not second.exists() and film.exists()


def test_remove_superseded_refuses_a_path_that_is_still_recorded(tmp_path: Path) -> None:
    """Remove_superseded() must refuse to unlink any path still in item_files."""

    removal, _library, files, _writes = _service(tmp_path)
    media = tmp_path / "media" / "Film" / "film.mkv"
    media.write_bytes(b"movie")
    files.record(_file(MOVIE, "default", media))

    with pytest.raises(ValueError, match="still recorded"):
        removal.remove_superseded(MOVIE, str(media))
    assert media.exists()


def _recorded_series(tmp_path: Path, files: ItemFileService) -> tuple[Path, Path]:
    show = tmp_path / "media" / "Show"
    first, second = show / "episode-1.mkv", show / "episode-2.mkv"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    files.record(_file(SERIES, "s01e01", first))
    files.record(_file(SERIES, "s01e02", second))
    return first, second


def test_the_final_write_commits_once_however_many_files_are_gone(tmp_path: Path) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    show = tmp_path / "media" / "Show"
    for number in range(1, 7):
        path = show / f"episode-{number}.mkv"
        path.write_bytes(b"episode")
        files.record(_file(SERIES, f"s01e0{number}", path))
    commits = 0

    def committed(_connection: object) -> None:
        nonlocal commits
        commits += 1

    def on_file(done: int, total: int) -> None:
        nonlocal commits
        if done == total - 1:
            commits = 0

    event.listen(Engine, "commit", committed)
    try:
        outcome = removals.remove_owned(SERIES, delete_files=True, on_file=on_file)
    finally:
        event.remove(Engine, "commit", committed)

    assert outcome.removed is True
    # Each commit rebuilds the title's summary while every other write waits.
    assert commits == 1


def test_a_title_kept_by_an_error_after_its_files_went_is_unmonitored(tmp_path: Path) -> None:
    def explode(_target: LibraryTarget) -> None:
        raise RuntimeError("boom")

    removals, library, files, _writes = _service(tmp_path, {"tv": explode})
    first, second = _recorded_series(tmp_path, files)

    with pytest.raises(RuntimeError, match="boom"):
        removals.remove_owned(SERIES, delete_files=True)

    assert (first.exists(), second.exists()) == (False, False)
    assert library.tv_record(SERIES).title == "Show"
    details = TargetDetailStore(create_library_engine(tmp_path / "library.db")).get(SERIES)
    assert details is not None and details.monitored is False


def test_another_write_lands_between_two_files_of_one_title(tmp_path: Path) -> None:
    removals, _library, files, writes = _service(tmp_path)
    first, second = _recorded_series(tmp_path, files)
    seen: list[tuple[bool, bool, bool]] = []

    def on_file(done: int, _total: int) -> None:
        if done != 1:
            return
        landed = Event()
        Thread(target=lambda: writes.run(landed.set), daemon=True).start()
        seen.append((landed.wait(5), first.exists(), second.exists()))

    outcome = removals.remove_owned(SERIES, delete_files=True, on_file=on_file)

    assert seen == [(True, False, True)]
    assert outcome.removed is True


def test_records_stay_until_every_file_of_a_title_is_gone(tmp_path: Path) -> None:
    # An item without its record reads as missing, and would be searched for.
    removals, _library, files, _writes = _service(tmp_path)
    first, _second = _recorded_series(tmp_path, files)
    progress: list[tuple[int, int, int, bool]] = []

    def on_file(done: int, total: int) -> None:
        progress.append((done, total, len(files.list(SERIES)), first.exists()))

    outcome = removals.remove_owned(SERIES, delete_files=True, on_file=on_file)

    assert progress == [(0, 2, 2, True), (1, 2, 2, False)]
    assert [file.status for file in outcome.files] == ["deleted", "deleted"]
    assert files.list(SERIES) == ()


def test_a_file_imported_while_its_title_is_deleted_goes_too(tmp_path: Path) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    _first, second = _recorded_series(tmp_path, files)
    imported = tmp_path / "media" / "Show" / "episode-1-upgrade.mkv"

    def on_file(done: int, _total: int) -> None:
        if done == 1:
            imported.write_bytes(b"better")
            files.record(_file(SERIES, "s01e01", imported))

    outcome = removals.remove_owned(SERIES, delete_files=True, on_file=on_file)

    assert outcome.removed is True
    assert imported.exists() is False
    assert {(file.path, file.status) for file in outcome.files} == {
        (str(imported), "deleted"),
        (str(second), "deleted"),
    }


def test_a_removal_stopped_between_files_can_be_finished_later(tmp_path: Path) -> None:
    removals, library, files, _writes = _service(tmp_path)
    first, second = _recorded_series(tmp_path, files)

    def stop(done: int, _total: int) -> None:
        if done == 1:
            raise RuntimeError("stopping")

    with pytest.raises(RuntimeError, match="stopping"):
        removals.remove_owned(SERIES, delete_files=True, on_file=stop)

    assert (first.exists(), second.exists()) == (False, True)
    assert library.tv_record(SERIES).title == "Show"
    assert len(files.list(SERIES)) == 2

    assert removals.remove_owned(SERIES, delete_files=True).removed is True
    assert second.exists() is False


def _multi_part(files: ItemFileService, target: LibraryTarget, item: str, *paths: Path) -> ItemFile:
    for path in paths:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"part")
    parts = tuple(
        ItemFilePart(str(path), size=4, position=index) for index, path in enumerate(paths)
    )
    path, size = header_of(parts)
    return files.record(ItemFile(None, target, item, path, "hdtv-720p", size=size, parts=parts))


def _chapters(tmp_path: Path) -> list[Path]:
    return [tmp_path / "media" / "Show" / f"{number}.mp3" for number in (1, 2, 3)]


def _refuse_unlink(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    unlink = os.unlink

    def refuse(path: str, *, dir_fd: int | None = None) -> None:
        if path == name:
            raise PermissionError(f"permission denied: {name!r}")
        unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr(solarr.library.target_removal.os, "unlink", refuse)


@pytest.mark.parametrize("other", (SERIES, MOVIE), ids=("sibling", "title"))
def test_single_item_removal_refuses_before_unlinking_when_secondary_part_is_shared(
    tmp_path: Path, other: LibraryTarget
) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    first, second, shared = _chapters(tmp_path)
    recorded = _multi_part(files, SERIES, "s01e01", first, second, shared)
    _multi_part(files, other, "s01e02" if other == SERIES else "default", shared)

    outcome = removals.remove_item_file(SERIES, "s01e01", delete_file=True)

    assert (outcome.status, outcome.record_removed) == ("failed", False)
    assert outcome.error is not None and str(shared) in outcome.error
    assert [part.status for part in outcome.parts] == ["preserved", "preserved", "failed"]
    assert first.exists() and second.exists() and shared.exists()
    assert files.get(SERIES, "s01e01") == recorded


def test_whole_target_removal_refuses_an_item_before_unlinking_any_of_its_shared_parts(
    tmp_path: Path,
) -> None:
    removals, library, files, _writes = _service(tmp_path)
    first, second, shared = _chapters(tmp_path)
    recorded = _multi_part(files, SERIES, "s01e01", first, second, shared)
    _multi_part(files, MOVIE, "default", shared)

    outcome = removals.remove_owned(SERIES, delete_files=True)

    assert outcome.removed is False
    assert first.exists() and second.exists() and shared.exists()
    assert files.get(SERIES, "s01e01") == recorded
    assert library.tv_record(SERIES).title == "Show"


@pytest.mark.parametrize("chain", (1, 2), ids=("sibling", "sibling-of-sibling"))
def test_whole_target_removal_keeps_every_part_a_refused_record_still_owns(
    tmp_path: Path, chain: int
) -> None:
    removals, library, files, _writes = _service(tmp_path)
    folder = tmp_path / "media" / "Show"
    linking = [folder / f"{number}.mp3" for number in range(1, chain + 2)]
    # Each item shares a part with the next, and the last with another title.
    recorded = {
        f"s01e0{number}": _multi_part(
            files, SERIES, f"s01e0{number}", *linking[max(number - 2, 0) : number]
        )
        for number in range(1, chain + 2)
    }
    _multi_part(files, MOVIE, "default", linking[-1])

    outcome = removals.remove_owned(SERIES, delete_files=True)

    assert outcome.removed is False
    assert [path.exists() for path in linking] == [True] * len(linking)
    for item, item_file in recorded.items():
        assert files.get(SERIES, item) == item_file
    assert [file.status for file in outcome.files] == ["failed"] * len(recorded)
    assert library.tv_record(SERIES).title == "Show"


@pytest.mark.parametrize("whole", (False, True), ids=("item", "title"))
def test_multi_part_removal_retains_surviving_parts_and_marks_unlinked_parts_missing_on_midway_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, whole: bool
) -> None:
    removals, library, files, _writes = _service(tmp_path)
    first, second, third = _chapters(tmp_path)
    recorded = _multi_part(files, SERIES, "s01e01", first, second, third)
    cover = first.parent / "cover.jpg"
    cover.write_bytes(b"art")
    with monkeypatch.context() as patched:
        _refuse_unlink(patched, "2.mp3")
        if whole:
            title = removals.remove_owned(SERIES, delete_files=True)
            assert title.removed is False
            [outcome] = title.files
        else:
            outcome = removals.remove_item_file(SERIES, "s01e01", delete_file=True)

    assert (outcome.status, outcome.record_removed) == ("failed", False)
    assert outcome.error is not None and str(second) in outcome.error
    assert [(part.path, part.status) for part in outcome.parts] == [
        (str(first), "deleted"),
        (str(second), "failed"),
        (str(third), "deleted"),
    ]
    held = files.get(SERIES, "s01e01")
    assert held is not None
    assert (held.id, held.path, held.size) == (recorded.id, str(first), 12)
    assert [(part.path, part.missing) for part in held.parts] == [
        (str(first), True),
        (str(second), False),
        (str(third), True),
    ]
    assert library.tv_record(SERIES).title == "Show"

    # Asked again, it finishes: what is gone says so, and the folder keeps its cover.
    again = removals.remove_item_file(SERIES, "s01e01", delete_file=True)

    assert (again.status, again.record_removed) == ("deleted", True)
    assert [part.status for part in again.parts] == [
        "already_missing",
        "deleted",
        "already_missing",
    ]
    assert files.get(SERIES, "s01e01") is None
    assert cover.read_bytes() == b"art"


def test_a_multi_part_item_with_nothing_left_on_disk_is_already_missing(tmp_path: Path) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    first, second, third = _chapters(tmp_path)
    _multi_part(files, SERIES, "s01e01", first, second, third)
    for path in (first, second, third):
        path.unlink()

    outcome = removals.remove_item_file(SERIES, "s01e01", delete_file=True)

    assert (outcome.status, outcome.record_removed) == ("already_missing", True)
    assert [part.status for part in outcome.parts] == ["already_missing"] * 3


def test_a_multi_part_item_of_a_title_goes_one_part_per_host_write(tmp_path: Path) -> None:
    removals, library, files, writes = _service(tmp_path)
    first, second, third = _chapters(tmp_path)
    _multi_part(files, SERIES, "s01e01", first, second, third)
    seen: list[tuple[int, int, bool, int]] = []

    def on_file(done: int, total: int) -> None:
        landed = Event()
        Thread(target=lambda: writes.run(landed.set), daemon=True).start()
        assert landed.wait(5)
        held = files.get(SERIES, "s01e01")
        assert held is not None
        # The record still owns every part, and claims none of them gone.
        assert not held.incomplete
        seen.append((done, total, third.exists(), len(held.parts)))

    outcome = removals.remove_owned(SERIES, delete_files=True, on_file=on_file)

    assert seen == [(0, 3, True, 3), (1, 3, True, 3), (2, 3, True, 3)]
    assert outcome.removed is True
    [file] = outcome.files
    assert (file.status, [part.status for part in file.parts]) == ("deleted", ["deleted"] * 3)
    assert not first.parent.exists() or not any(first.parent.iterdir())
    with pytest.raises(LookupError):
        library.tv_record(SERIES)


def test_two_items_sharing_every_part_go_with_their_title(tmp_path: Path) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    first, second, _third = _chapters(tmp_path)
    _multi_part(files, SERIES, "s01e01", first, second)
    _multi_part(files, SERIES, "s01e02", first, second)

    outcome = removals.remove_owned(SERIES, delete_files=True)

    assert outcome.removed is True
    assert [file.status for file in outcome.files] == ["deleted", "already_missing"]
    assert not first.exists() and not second.exists()
