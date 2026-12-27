"""Library removals that run in the background (ADR-0088)."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from solarr.api import create_app
from solarr.library import LibraryDetailService
from solarr.library_removals import (
    LibraryRemoval,
    LibraryRemovalRunner,
    RemovalTitleState,
)
from solarr.media import LibraryTarget
from solarr.missing_files import MissingFileScan, UnmonitorDeletedSettings
from solarr.storage import (
    HostSettingsStore,
    ItemMonitoringStore,
    RootFolderStore,
    TargetDetailStore,
    create_library_engine,
)
from solarr.upgrades import ItemFileService

from .test_library_file_removal import HEADERS, MOVIE, SERIES, _file, _service

PENDING, REMOVED, FAILED = (
    RemovalTitleState.PENDING,
    RemovalTitleState.REMOVED,
    RemovalTitleState.FAILED,
)


def _until[T](read: Callable[[], T], done: Callable[[T], bool]) -> T:
    deadline = monotonic() + 30
    while not done(value := read()):
        assert monotonic() < deadline, f"still {value!r}"
        sleep(0.005)
    return value


def _finished(runner: LibraryRemovalRunner, removal: LibraryRemoval) -> LibraryRemoval:
    return _until(lambda: runner.get(removal.id), lambda current: current.ended is not None)


def _episodes(tmp_path: Path, files: ItemFileService) -> tuple[Path, Path]:
    paths = tuple(tmp_path / "media" / "Show" / f"episode-{number}.mkv" for number in (1, 2))
    for number, path in enumerate(paths, start=1):
        path.write_bytes(b"episode")
        files.record(_file(SERIES, f"s01e0{number}", path))
    return paths[0], paths[1]


def _monitored(tmp_path: Path, target: LibraryTarget) -> bool:
    details = TargetDetailStore(create_library_engine(tmp_path / "library.db")).get(target)
    assert details is not None
    return details.monitored


def test_a_missing_file_scan_leaves_a_title_being_removed_alone(tmp_path: Path) -> None:
    removals, _library, files, writes = _service(tmp_path)
    first, _second = _episodes(tmp_path, files)
    engine = create_library_engine(tmp_path / "library.db")
    scan = MissingFileScan(
        files,
        LibraryDetailService(TargetDetailStore(engine), ItemMonitoringStore(engine), writes),
        RootFolderStore(engine).get,
        tuple,
        removals.removing,
        lambda _target: None,
        UnmonitorDeletedSettings(HostSettingsStore(engine)),
        writes,
    )
    between: list[tuple[bool, str | None, int]] = []

    def on_file(done: int, _total: int) -> None:
        if done == 1:
            skipped = scan.scan(SERIES).skipped
            between.append((first.exists(), skipped, len(files.list(SERIES))))

    assert removals.remove_owned(SERIES, delete_files=True, on_file=on_file).removed is True
    # Forgotten here, the episode would be wanted and downloaded again.
    assert between == [(False, "its files are being removed", 2)]
    assert removals.removing() == ()


def test_a_removal_stopped_before_its_first_file_changes_nothing(tmp_path: Path) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    first, _second = _episodes(tmp_path, files)

    def stop(_done: int, _total: int) -> None:
        raise RuntimeError("stopped")

    with pytest.raises(RuntimeError, match="stopped"):
        removals.remove_owned(SERIES, delete_files=True, on_file=stop)
    assert first.exists()
    assert _monitored(tmp_path, SERIES) is True
    assert removals.removing() == ()


def test_start_answers_while_the_host_is_busy_writing(tmp_path: Path) -> None:
    removals, _library, files, writes = _service(tmp_path)
    first, _second = _episodes(tmp_path, files)
    holding, release = Event(), Event()

    def hold() -> None:
        holding.set()
        release.wait(30)

    holder = Thread(target=lambda: writes.run(hold))
    holder.start()
    assert holding.wait(30)
    runner = LibraryRemovalRunner(removals)
    answered: list[LibraryRemoval] = []
    starting = Thread(target=lambda: answered.append(runner.start((SERIES,), delete_files=True)))
    starting.start()
    starting.join(5)
    try:
        assert len(answered) == 1
        assert answered[0].ended is None
        assert [title.state for title in answered[0].titles] == [PENDING]
        assert first.exists()
    finally:
        release.set()
        holder.join(30)
    assert [title.state for title in _finished(runner, answered[0]).titles] == [REMOVED]
    assert first.exists() is False
    runner.shutdown()


@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses directory permissions")
def test_each_title_keeps_its_own_outcome_and_only_its_failed_files(tmp_path: Path) -> None:
    removals, library, files, _writes = _service(tmp_path)
    first, _second = _episodes(tmp_path, files)
    gone = tmp_path / "media" / "Show" / "episode-2.mkv"
    gone.unlink()
    film = tmp_path / "media" / "Film" / "film.mkv"
    film.write_bytes(b"film")
    files.record(_file(MOVIE, "default", film))
    runner = LibraryRemovalRunner(removals)

    first.parent.chmod(0o500)
    try:
        ended = _finished(runner, runner.start((SERIES, MOVIE), delete_files=True))
    finally:
        first.parent.chmod(0o700)
        runner.shutdown()

    series, movie = ended.titles
    assert (series.state, movie.state) == (FAILED, REMOVED)
    assert [(file.path, file.status) for file in series.failed_files] == [(str(first), "failed")]
    assert series.failed_files[0].error
    assert series.error == "1 managed file could not be deleted"
    assert movie.failed_files == ()
    assert library.tv_record(SERIES).title == "Show"
    assert film.exists() is False


def test_an_unexpected_error_fails_one_title_and_the_rest_continue(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def explode(_target: LibraryTarget) -> None:
        raise RuntimeError("boom")

    removals, _library, _files, _writes = _service(tmp_path, {"tv": explode})
    runner = LibraryRemovalRunner(removals)
    with caplog.at_level(logging.INFO, logger="solarr.library_removals"):
        ended = _finished(runner, runner.start((SERIES, MOVIE)))
        runner.shutdown()

    assert [title.state for title in ended.titles] == [FAILED, REMOVED]
    assert ended.titles[0].error == "RuntimeError: boom"
    crashed = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert len(crashed) == 1
    assert crashed[0].exc_info is not None and "tv/show" in crashed[0].getMessage()


def test_a_title_in_two_removals_fails_only_in_the_second(tmp_path: Path) -> None:
    removals, _library, _files, _writes = _service(tmp_path)
    runner = LibraryRemovalRunner(removals)
    first = runner.start((SERIES,))
    second = runner.start((SERIES, MOVIE))

    assert [title.state for title in _finished(runner, first).titles] == [REMOVED]
    ended = _finished(runner, second)
    runner.shutdown()

    assert [title.state for title in ended.titles] == [FAILED, REMOVED]
    assert ended.titles[0].error


def test_shutdown_stops_at_the_next_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    removals, library, files, _writes = _service(tmp_path)
    first, second = _episodes(tmp_path, files)
    deleting, release = Event(), Event()
    unlink = os.unlink

    def slow_unlink(path: str, *, dir_fd: int | None = None) -> None:
        if path == first.name:
            deleting.set()
            release.wait(30)
        unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr("solarr.library.os.unlink", slow_unlink)
    runner = LibraryRemovalRunner(removals)
    removal = runner.start((SERIES, MOVIE), delete_files=True)
    assert deleting.wait(30)
    stopping = Thread(target=runner.shutdown)
    stopping.start()

    def refused() -> bool:
        # Started removals are refused from the moment shutdown begins.
        with suppress(RuntimeError):
            runner.start((LibraryTarget("movie", "other"),))
            return False
        return True

    _until(refused, bool)
    release.set()
    stopping.join(30)

    assert stopping.is_alive() is False
    assert (first.exists(), second.exists()) == (False, True)
    assert library.tv_record(SERIES).title == "Show"
    assert library.movie_record(MOVIE).title == "Film"
    # Its deleted episode will read as missing, and must not be downloaded again.
    assert _monitored(tmp_path, SERIES) is False
    assert _monitored(tmp_path, MOVIE) is True
    stopped = runner.get(removal.id)
    assert stopped.ended is None
    assert stopped.titles[1].state is PENDING


def test_empty_and_repeated_targets_are_refused(tmp_path: Path) -> None:
    runner = LibraryRemovalRunner(_service(tmp_path)[0])
    with pytest.raises(ValueError, match="at least one"):
        runner.start(())
    with pytest.raises(ValueError, match="twice"):
        runner.start((MOVIE, MOVIE))
    with pytest.raises(LookupError):
        runner.get("unknown")
    assert runner.list() == ()
    runner.shutdown()


def test_only_the_newest_finished_removals_are_kept(tmp_path: Path) -> None:
    removals, _library, _files, writes = _service(tmp_path)
    now = datetime(2026, 12, 27, 12, tzinfo=UTC)
    runner = LibraryRemovalRunner(removals, keep_finished=2, clock=lambda: now)
    ids: list[str] = []
    for number in range(3):
        removal = runner.start((LibraryTarget("movie", f"gone-{number}"),))
        ids.append(_finished(runner, removal).id)
    # Whoever follows a recent one can still read how it ended.
    assert [removal.id for removal in runner.list()] == ids
    now += timedelta(hours=1, seconds=1)
    ids.append(_finished(runner, runner.start((LibraryTarget("movie", "later"),))).id)
    ids = ids[1:]
    assert [removal.id for removal in runner.list()] == ids[1:]

    holding, release = Event(), Event()
    holder = Thread(target=lambda: writes.run(lambda: (holding.set(), release.wait(30))))
    holder.start()
    assert holding.wait(30)
    running = [runner.start((LibraryTarget("movie", f"held-{number}"),)).id for number in range(4)]
    assert [removal.id for removal in runner.list()] == [*ids[1:], *running]
    release.set()
    holder.join(30)
    runner.shutdown()


def test_progress_counts_the_files_of_the_title_being_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    _first, second = _episodes(tmp_path, files)
    reached, release = Event(), Event()
    unlink = os.unlink

    def slow_unlink(path: str, *, dir_fd: int | None = None) -> None:
        if path == second.name:
            reached.set()
            release.wait(30)
        unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr("solarr.library.os.unlink", slow_unlink)
    runner = LibraryRemovalRunner(removals)
    removal = runner.start((SERIES,), delete_files=True)
    assert reached.wait(30)
    title = runner.get(removal.id).titles[0]
    release.set()
    runner.shutdown()

    assert (title.state, title.files_done, title.files_total) == (
        RemovalTitleState.REMOVING,
        1,
        2,
    )


def test_the_native_api_starts_a_removal_and_follows_it(tmp_path: Path) -> None:
    root = tmp_path / "media"
    media = root / "Film" / "film.mkv"
    media.parent.mkdir(parents=True)
    media.write_bytes(b"movie")
    app = create_app(tmp_path / "api.db", "api-secret")

    with TestClient(app, headers=HEADERS) as client:
        client.post("/api/v1/root-folders", json={"path": str(root)}).raise_for_status()
        client.post(
            "/api/v1/movies",
            json={
                "key": "film",
                "title": "Film",
                "details": {"path": str(media.parent), "root_folder": str(root)},
                "editions": [{"key": "default", "is_default": True}],
            },
        ).raise_for_status()
        app.state.runtime.item_files.record(_file(MOVIE, "default", media))

        started = client.post(
            "/api/v1/library-removals", json={"targets": ["movie/film"], "delete_files": True}
        )
        path = f"/api/v1/library-removals/{started.json()['id']}"
        ended = _until(
            lambda: client.get(path).json(), lambda current: current["state"] == "finished"
        )
        listed = client.get("/api/v1/library-removals").json()
        unknown = client.get("/api/v1/library-removals/unknown")
        empty = client.post("/api/v1/library-removals", json={"targets": []})

    assert started.status_code == 202
    assert started.json() | {"id": "", "created": ""} == {
        "id": "",
        "state": "running",
        "created": "",
        "ended": None,
        "delete_files": True,
        "total": 1,
        "removed": 0,
        "failed": 0,
        "titles": [
            {
                "target": "movie/film",
                "owner": "movie",
                "key": "film",
                "title": "Film",
                "state": "pending",
                "files_done": 0,
                "files_total": 0,
                "failed_files": [],
                "error": None,
            }
        ],
    }
    assert (ended["removed"], ended["failed"], ended["titles"][0]["state"]) == (1, 0, "removed")
    assert ended["ended"] is not None
    assert listed == [ended]
    assert media.exists() is False
    assert (unknown.status_code, empty.status_code) == (404, 422)
