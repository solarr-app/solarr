"""Import/removal serialization at the shared host-write boundary."""

from __future__ import annotations

import os
from pathlib import Path
from threading import Event, Thread

import pytest

import solarr.imports.placement
import solarr.library.target_removal
from solarr.files.records import ItemFile
from solarr.host import WriteCoordinator
from solarr.library.service import RootFolderService
from solarr.library.target_removal import TargetRemovalService
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord
from solarr.storage.database import create_library_engine
from solarr.storage.details import TargetDetails
from solarr.storage.folders import RootFolder, RootFolderStore

from . import test_acquisition as acquisition_tests
from .test_acquisition import Pipeline

TARGET = LibraryTarget("movie", "blade-runner")


def _services(
    tmp_path: Path,
) -> tuple[Pipeline, TargetRemovalService, WriteCoordinator, Path]:
    target_path = tmp_path / "library" / "Blade Runner (1982)"

    def target_exists(target: LibraryTarget) -> bool:
        try:
            pipeline.store.movie_record(target)
        except LookupError:
            return False
        return True

    build = acquisition_tests._build_pipeline
    pipeline = build(
        tmp_path,
        paths={TARGET: str(target_path)},
        seams=acquisition_tests.Seams(target_exists=target_exists),
    )
    writes = pipeline.writes
    pipeline.library_root.mkdir(exist_ok=True)
    engine = create_library_engine(tmp_path / "library.db")
    roots = RootFolderService(RootFolderStore(engine), writes)
    roots.add(RootFolder(None, str(pipeline.library_root)))
    pipeline.details.record(
        TargetDetails(TARGET, str(target_path), root_folder=str(pipeline.library_root))
    )

    removals = TargetRemovalService(
        pipeline.profiles,
        pipeline.files,
        pipeline.details,
        roots,
        writes,
        {"movie": pipeline.store.remove_movie},
    )
    return pipeline, removals, writes, target_path


def _run_import(
    pipeline: Pipeline,
    acquisition_id: str,
    result: list[AcquisitionRecord],
    errors: list[Exception],
) -> None:
    try:
        result.append(pipeline.imports.import_completed(acquisition_id))
    except Exception as error:  # noqa: BLE001 - captured from worker thread
        errors.append(error)


def test_import_that_wins_the_write_lock_is_removed_as_one_complete_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, removals, _writes, target_path = _services(tmp_path)
    acquisition = pipeline.service.start(TARGET, ("default",))
    placing = Event()
    release_placement = Event()
    removal_finished = Event()
    imported: list[AcquisitionRecord] = []
    errors: list[Exception] = []
    original_place = solarr.imports.placement._place

    def controlled_place(source: Path, destination: Path) -> None:
        placing.set()
        if not release_placement.wait(60):
            raise TimeoutError("test did not release import placement")
        original_place(source, destination)

    def remove() -> None:
        try:
            removals.remove_owned(TARGET, delete_files=True)
            removal_finished.set()
        except Exception as error:  # noqa: BLE001 - captured from worker thread
            errors.append(error)

    monkeypatch.setattr(solarr.imports.placement, "_place", controlled_place)
    import_thread = Thread(
        target=_run_import,
        args=(pipeline, acquisition.id, imported, errors),
    )
    removal_thread = Thread(target=remove)
    import_thread.start()
    assert placing.wait(30)
    removal_thread.start()
    assert removal_finished.wait(0.05) is False
    release_placement.set()
    import_thread.join(30)
    removal_thread.join(30)

    assert errors == []
    assert imported[0].state == "imported"
    assert removal_finished.is_set()
    assert target_path.exists()
    assert tuple(target_path.iterdir()) == ()
    assert pipeline.files.get(TARGET, "default") is None
    with pytest.raises(LookupError):
        pipeline.store.movie_record(TARGET)


def test_removal_that_wins_the_write_lock_prevents_late_import_placement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, removals, _writes, target_path = _services(tmp_path)
    acquisition = pipeline.service.start(TARGET, ("default",))
    target_path.mkdir(parents=True)
    destination = target_path / "Blade Runner (1982).mkv"
    destination.write_bytes(b"old")
    pipeline.files.record(ItemFile(None, TARGET, "default", str(destination), "bluray-1080p"))
    deleting = Event()
    release_delete = Event()
    placement_called = Event()
    removal_finished = Event()
    imported: list[AcquisitionRecord] = []
    errors: list[Exception] = []
    original_unlink = os.unlink

    def controlled_unlink(path: str, *, dir_fd: int | None = None) -> None:
        deleting.set()
        if not release_delete.wait(60):
            raise TimeoutError("test did not release physical deletion")
        original_unlink(path, dir_fd=dir_fd)

    def unexpected_place(source: Path, target: Path) -> None:
        del source, target
        placement_called.set()

    def remove() -> None:
        try:
            removals.remove_owned(TARGET, delete_files=True)
            removal_finished.set()
        except Exception as error:  # noqa: BLE001 - captured from worker thread
            errors.append(error)

    monkeypatch.setattr(solarr.library.target_removal.os, "unlink", controlled_unlink)
    monkeypatch.setattr(solarr.imports.placement, "_place", unexpected_place)
    removal_thread = Thread(target=remove)
    import_thread = Thread(
        target=_run_import,
        args=(pipeline, acquisition.id, imported, errors),
    )
    removal_thread.start()
    assert deleting.wait(30)
    import_thread.start()
    assert placement_called.wait(0.05) is False
    release_delete.set()
    removal_thread.join(30)
    import_thread.join(30)

    assert errors == []
    assert removal_finished.is_set()
    assert imported[0].state == "failed"
    assert imported[0].message == "the title this download was for is no longer in the library"
    assert placement_called.is_set() is False
    assert destination.exists() is False
    assert pipeline.files.get(TARGET, "default") is None
