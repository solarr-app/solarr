"""Symlink refusal and out-of-lock cross-FS staging for automated import."""

from __future__ import annotations

import errno
from pathlib import Path
from threading import Event, Thread
from typing import cast

import pytest

import solarr.acquisition_import
from solarr.acquisition_content import TransferNotVisible, content_files
from solarr.acquisition_import import _place, _place_regular, _stage_copy_regular
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus

from .test_acquisition import _build_pipeline
from .test_library_import_removal_race import _services
from .test_pack_import import _KEYS, _complete, _grab, _paths, _pipeline, _season

TARGET = LibraryTarget("movie", "blade-runner")


def test_content_files_skips_symlinked_videos(tmp_path: Path) -> None:
    secret = tmp_path / "secret.db"
    secret.write_bytes(b"host-secret")
    link = tmp_path / "Movie.2024.1080p.mkv"
    link.symlink_to(secret)

    with pytest.raises(TransferNotVisible):
        content_files([str(link)])

    real = tmp_path / "Real.Movie.2024.1080p.mkv"
    real.write_bytes(b"video-data")
    assert content_files([str(link), str(real)]) == [real]


def test_place_helpers_refuse_symlinks_on_link_and_copy_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = tmp_path / "secret.db"
    secret.write_bytes(b"host-secret")
    link = tmp_path / "Movie.2024.1080p.mkv"
    link.symlink_to(secret)
    destination = tmp_path / "library" / "Movie (2024).mkv"
    destination.parent.mkdir(parents=True)

    def cross_device(src: Path, dst: Path, *, follow_symlinks: bool = True) -> None:
        del src, dst, follow_symlinks
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    # _place_regular / _place hardlink path refuses symlink without creating destination.
    with pytest.raises(ValueError, match="not a regular file"):
        _place_regular(link, destination)
    assert not destination.exists()

    with pytest.raises(ValueError, match="not a regular file"):
        _place(link, destination)
    assert not destination.exists()

    # Copy fallback path refuses symlink when os.link raises EXDEV.
    with monkeypatch.context() as patch:
        patch.setattr(solarr.acquisition_import.os, "link", cross_device)
        with pytest.raises(ValueError, match="not a regular file"):
            _place_regular(link, destination)
    assert not destination.exists()

    with pytest.raises(ValueError, match="not a regular file"):
        _stage_copy_regular(link, destination)
    assert list(destination.parent.iterdir()) == []


def test_automated_import_refuses_symlinked_video_transfer(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)
    secret = tmp_path / "solarr-secret.db"
    secret.write_bytes(b"sensitive-data")
    transfer_dir = pipeline.downloads / "Blade.Runner.1982.1080p"
    transfer_dir.mkdir(parents=True)
    link = transfer_dir / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"
    link.symlink_to(secret)

    record = pipeline.service.start(TARGET, ("default",))
    pipeline.channel.scripts[("client", "status")] = lambda call: DownloadStatus(
        cast(DownloadHandle, call.arguments[0]),
        DownloadState.COMPLETED,
        "complete",
        (str(link),),
    )

    outcome = pipeline.imports.import_completed(record.id)

    assert outcome.state is AcquisitionState.GRABBED
    assert outcome.import_failures
    # The file is there; the download client's settings would not fix a link.
    assert outcome.import_failures[0].unseen is False
    assert "is a link, which is never followed" in outcome.import_failures[0].reason
    assert pipeline.files.get(TARGET, "default") is None
    assert not list(pipeline.library_root.rglob("*.mkv"))


def test_single_file_cross_fs_copy_releases_write_coordinator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _removals, writes, target_path = _services(tmp_path)
    record = pipeline.service.start(TARGET, ("default",))
    source = pipeline.downloads / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"movie-bytes")
    pipeline.channel.scripts[("client", "status")] = lambda call: DownloadStatus(
        cast(DownloadHandle, call.arguments[0]),
        DownloadState.COMPLETED,
        "complete",
        (str(source),),
    )

    copying = Event()
    release_copy = Event()
    original_copy = solarr.acquisition_import._copy_regular

    def cross_device(src: Path, dst: Path, *, follow_symlinks: bool = True) -> None:
        del src, dst, follow_symlinks
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    def paused_copy(src: Path, staged: Path) -> None:
        copying.set()
        if not release_copy.wait(60):
            raise TimeoutError("test did not release copy")
        original_copy(src, staged)

    monkeypatch.setattr(solarr.acquisition_import.os, "link", cross_device)
    monkeypatch.setattr(solarr.acquisition_import, "_copy_regular", paused_copy)

    imported: list[AcquisitionRecord] = []
    errors: list[Exception] = []

    def run() -> None:
        try:
            imported.append(pipeline.imports.import_completed(record.id))
        except Exception as error:  # noqa: BLE001 - captured from worker thread
            errors.append(error)

    worker = Thread(target=run)
    worker.start()
    assert copying.wait(30)

    concurrent_write_ran = Event()
    write_thread = Thread(target=lambda: writes.run(concurrent_write_ran.set))
    write_thread.start()
    assert concurrent_write_ran.wait(30), "WriteCoordinator was blocked during cross-FS copy"
    write_thread.join(30)

    release_copy.set()
    worker.join(30)

    assert errors == []
    assert imported[0].state is AcquisitionState.IMPORTED
    placed = target_path / "Blade Runner (1982).mkv"
    assert placed.read_bytes() == b"movie-bytes"
    assert list(target_path.glob("*.solarr-import")) == []


def test_pack_cross_fs_import_copies_once_without_holding_write_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = _pipeline(tmp_path)
    record = _grab(pipeline, _KEYS[:2])
    _complete(
        pipeline,
        monkeypatch,
        {
            "Pack.Show.S01E01.1080p.BluRay.x264-GRP.mkv": 4096,
            "Pack.Show.S01E02.1080p.BluRay.x264-GRP.mkv": 4096,
        },
    )
    copied: list[str] = []
    original_copy = solarr.acquisition_import._copy_regular
    first_copying = Event()
    release_copy = Event()

    def cross_device(src: Path, dst: Path, *, follow_symlinks: bool = True) -> None:
        del src, dst, follow_symlinks
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    def counting_copy(src: Path, staged: Path) -> None:
        copied.append(src.name)
        if len(copied) == 1:
            first_copying.set()
            if not release_copy.wait(60):
                raise TimeoutError("test did not release copy")
        original_copy(src, staged)

    monkeypatch.setattr(solarr.acquisition_import.os, "link", cross_device)
    monkeypatch.setattr(solarr.acquisition_import, "_copy_regular", counting_copy)

    imported: list[AcquisitionRecord] = []
    errors: list[Exception] = []

    def run() -> None:
        try:
            imported.append(pipeline.imports.import_completed(record.id))
        except Exception as error:  # noqa: BLE001 - captured from worker thread
            errors.append(error)

    worker = Thread(target=run)
    worker.start()
    assert first_copying.wait(30)

    concurrent_write_ran = Event()
    pipeline.writes.run(concurrent_write_ran.set)
    assert concurrent_write_ran.is_set()

    release_copy.set()
    worker.join(30)

    assert errors == []
    assert imported[0].state is AcquisitionState.IMPORTED
    assert sorted(copied) == [
        "Pack.Show.S01E01.1080p.BluRay.x264-GRP.mkv",
        "Pack.Show.S01E02.1080p.BluRay.x264-GRP.mkv",
    ]
    assert sorted(_paths(pipeline)) == list(_KEYS[:2])
    assert list(_season(pipeline).glob("*.solarr-import")) == []


def test_pack_cross_fs_import_handles_partial_copy_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = _pipeline(tmp_path)
    record = _grab(pipeline, _KEYS[:2])
    _complete(
        pipeline,
        monkeypatch,
        {
            "Pack.Show.S01E01.1080p.BluRay.x264-GRP.mkv": 4096,
            "Pack.Show.S01E02.1080p.BluRay.x264-GRP.mkv": 4096,
        },
    )
    original_copy = solarr.acquisition_import._copy_regular

    def cross_device(src: Path, dst: Path, *, follow_symlinks: bool = True) -> None:
        del src, dst, follow_symlinks
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    def fail_second(src: Path, staged: Path) -> None:
        if "S01E02" in src.name:
            raise OSError(errno.ENOSPC, "No space left on device")
        original_copy(src, staged)

    monkeypatch.setattr(solarr.acquisition_import.os, "link", cross_device)
    monkeypatch.setattr(solarr.acquisition_import, "_copy_regular", fail_second)

    outcome = pipeline.imports.import_completed(record.id)

    assert outcome.state is AcquisitionState.GRABBED
    assert sorted(_paths(pipeline)) == ["s01e01"]
    assert len(outcome.import_failures) == 1
    assert "No space left on device" in outcome.import_failures[0].reason
    assert list(_season(pipeline).glob("*.solarr-import")) == []


def test_cross_fs_copy_cleans_up_staged_file_when_target_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, removals, _writes, target_path = _services(tmp_path)
    record = pipeline.service.start(TARGET, ("default",))
    source = pipeline.downloads / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"movie-bytes")
    pipeline.channel.scripts[("client", "status")] = lambda call: DownloadStatus(
        cast(DownloadHandle, call.arguments[0]),
        DownloadState.COMPLETED,
        "complete",
        (str(source),),
    )

    copying = Event()
    release_copy = Event()
    original_copy = solarr.acquisition_import._copy_regular

    def cross_device(src: Path, dst: Path, *, follow_symlinks: bool = True) -> None:
        del src, dst, follow_symlinks
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    def paused_copy(src: Path, staged: Path) -> None:
        copying.set()
        if not release_copy.wait(60):
            raise TimeoutError("test did not release copy")
        original_copy(src, staged)

    monkeypatch.setattr(solarr.acquisition_import.os, "link", cross_device)
    monkeypatch.setattr(solarr.acquisition_import, "_copy_regular", paused_copy)

    imported: list[AcquisitionRecord] = []
    errors: list[Exception] = []

    def run() -> None:
        try:
            imported.append(pipeline.imports.import_completed(record.id))
        except Exception as error:  # noqa: BLE001 - captured from worker thread
            errors.append(error)

    worker = Thread(target=run)
    worker.start()
    assert copying.wait(30)

    removals.remove_owned(TARGET, delete_files=True)
    release_copy.set()
    worker.join(30)

    assert errors == []
    assert imported[0].state is AcquisitionState.FAILED
    assert "no longer in the library" in imported[0].message
    assert list(target_path.glob("*.solarr-import")) == []
