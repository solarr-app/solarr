"""Removing an imported or failed entry with its data reaches its transfer (ADR-0071).

The service-level tests own the guards; the API tests own which surface asks
for it: the native remove and block do, the compatibility queue does not.
"""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from solarr.events import AcquisitionUpdated, EventBus
from solarr.files.records import ItemFile, ItemFilePart, header_of
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState

from .test_acquisition import Pipeline, _build_pipeline
from .test_acquisition import pipeline as pipeline  # noqa: PLC0414 -- re-exported fixture
from .test_blocklist import HEADERS, _add, _block, _client_removals, _runtime, _search
from .test_blocklist import client as client  # noqa: PLC0414 -- re-exported fixture

_RELEASE = "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"


def _imported(pipeline: Pipeline) -> tuple[AcquisitionRecord, Path, Path]:
    """One imported movie, its transfer's payload and its hardlinked library file."""

    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    imported = pipeline.imports.import_completed(record.id)
    assert imported.state is AcquisitionState.IMPORTED, imported.message
    library_file = Path(imported.files[0])
    payload = pipeline.downloads / _RELEASE
    assert payload.stat().st_ino == library_file.stat().st_ino
    return imported, payload, library_file


def _transfer(pipeline: Pipeline, record: AcquisitionRecord) -> Path:
    return pipeline.downloads / f"{record.handle}.transfer"


def test_removing_an_imported_entry_with_its_data_removes_its_transfer_not_the_library_file(
    pipeline: Pipeline,
) -> None:
    imported, payload, library_file = _imported(pipeline)

    removed = pipeline.removal.remove(imported.id, delete_data=True, settled_transfer=True)

    assert (removed.deleted_data, removed.detached) == (True, "")
    assert not payload.exists()
    assert not _transfer(pipeline, imported).exists()
    # The hardlink in the library is its own name for the same bytes.
    assert library_file.is_file()
    assert pipeline.service.history(imported.id)[-1].message == (
        "removed from the download client with its data"
    )


def test_an_imported_transfer_is_left_alone_unless_its_data_is_to_be_deleted(
    pipeline: Pipeline,
) -> None:
    imported, payload, _library = _imported(pipeline)

    removed = pipeline.removal.remove(imported.id, settled_transfer=True)

    assert (removed.deleted_data, removed.detached) == (False, "")
    assert payload.is_file() and _transfer(pipeline, imported).is_file()


def test_without_the_native_ask_an_imported_transfer_is_never_reached(
    pipeline: Pipeline,
) -> None:
    imported, payload, _library = _imported(pipeline)

    removed = pipeline.removal.remove(imported.id, delete_data=True)

    assert removed.deleted_data is False
    assert payload.is_file() and _transfer(pipeline, imported).is_file()


def test_a_transfer_whose_file_is_the_library_file_is_left_with_its_data(
    pipeline: Pipeline,
) -> None:
    imported, _payload, library_file = _imported(pipeline)
    # The client reports the library's own file as the transfer's, as when the
    # library sits under the client's save path.
    _transfer(pipeline, imported).write_text(str(library_file))

    removed = pipeline.removal.remove(imported.id, delete_data=True, settled_transfer=True)

    assert removed.deleted_data is False
    assert removed.detached == (
        f"left in the download client: its file {library_file} is a library file"
    )
    assert library_file.is_file() and _transfer(pipeline, imported).is_file()


def test_a_name_differing_only_in_case_that_is_the_library_file_is_left_with_its_data(
    pipeline: Pipeline,
) -> None:
    imported, _payload, library_file = _imported(pipeline)
    # A case-insensitive mount spells the library file under another case; on
    # this filesystem a link at that name stands in for the same entry.
    alias = library_file.with_name(library_file.name.swapcase())
    os.link(library_file, alias)
    _transfer(pipeline, imported).write_text(str(alias))

    removed = pipeline.removal.remove(imported.id, delete_data=True, settled_transfer=True)

    assert removed.deleted_data is False
    assert removed.detached == (f"left in the download client: its file {alias} is a library file")
    assert library_file.is_file()


def test_a_library_hardlink_that_kept_its_name_does_not_hold_the_transfer(
    pipeline: Pipeline,
) -> None:
    """With renaming off, the library file is another directory's entry of the same name."""

    imported, payload, library_file = _imported(pipeline)
    kept = payload.rename(payload.with_name(library_file.name))
    _transfer(pipeline, imported).write_text(str(kept))

    removed = pipeline.removal.remove(imported.id, delete_data=True, settled_transfer=True)

    assert (removed.deleted_data, removed.detached) == (True, "")
    assert library_file.is_file() and not kept.exists()


def test_a_transfer_reaching_the_library_file_by_another_path_is_left_with_its_data(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    imported, _payload, library_file = _imported(pipeline)
    # The client sees the library through a symlink, or a second mount of it.
    alias = tmp_path / "library-alias"
    alias.symlink_to(library_file.parent, target_is_directory=True)
    _transfer(pipeline, imported).write_text(str(alias / library_file.name))

    removed = pipeline.removal.remove(imported.id, delete_data=True, settled_transfer=True)

    assert removed.deleted_data is False
    assert removed.detached.endswith("is a library file")
    assert library_file.is_file()


def test_a_grabbed_transfer_holding_a_library_file_is_left_with_its_data(
    pipeline: Pipeline,
) -> None:
    """A pack imported in part, whose client saves inside a library root."""

    grabbed = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    assert grabbed.state is AcquisitionState.GRABBED
    library_file = pipeline.library_root / "Blade Runner (1982)" / "Blade Runner.mkv"
    library_file.parent.mkdir(parents=True)
    library_file.write_bytes(b"imported")
    pipeline.files.record(
        ItemFile(None, grabbed.target, "default", str(library_file), "bluray-1080p")
    )
    _transfer(pipeline, grabbed).write_text(str(library_file))

    removed = pipeline.removal.remove(grabbed.id, delete_data=True)

    assert removed.deleted_data is False
    assert removed.detached == (
        f"left in the download client: its file {library_file} is a library file"
    )
    assert library_file.is_file() and _transfer(pipeline, grabbed).is_file()
    with pytest.raises(LookupError):
        pipeline.acquisitions.get(grabbed.id)


def test_a_grabbed_transfer_that_lists_no_files_keeps_its_data_once_some_were_imported(
    pipeline: Pipeline,
) -> None:
    """Files are known only for a completed transfer that lists them."""

    grabbed = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    library_file = pipeline.library_root / "Blade Runner (1982)" / "Blade Runner.mkv"
    library_file.parent.mkdir(parents=True)
    library_file.write_bytes(b"imported")
    pipeline.files.record(
        ItemFile(
            None,
            grabbed.target,
            "default",
            str(library_file),
            "bluray-1080p",
            acquisition_id=grabbed.id,
        )
    )
    _transfer(pipeline, grabbed).write_text(str(library_file))
    # The client no longer reports it complete, so it lists no files.
    (pipeline.downloads / f"{grabbed.handle}.stalled").write_text("missing files")

    removed = pipeline.removal.remove(grabbed.id, delete_data=True)

    assert removed.deleted_data is False
    assert removed.detached.startswith("left in the download client: it does not list")
    assert library_file.is_file() and _transfer(pipeline, grabbed).is_file()


def test_a_grabbed_transfer_holding_no_library_file_is_removed_with_its_data(
    pipeline: Pipeline,
) -> None:
    grabbed = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    payload = pipeline.downloads / _RELEASE
    assert payload.is_file()

    removed = pipeline.removal.remove(grabbed.id, delete_data=True)

    assert (removed.deleted_data, removed.detached) == (True, "")
    assert not payload.exists() and not _transfer(pipeline, grabbed).exists()


def test_an_automatic_removal_leaves_a_transfer_no_imported_entry_is_bound_to(
    pipeline: Pipeline,
) -> None:
    imported, payload, _library = _imported(pipeline)
    assert imported.download_client is not None and imported.handle is not None
    # The entry is cleared between the pass's listing and its removal.
    pipeline.removal.remove(imported.id)

    reason = pipeline.removal.remove_finished_transfer(
        imported.download_client, imported.handle, require_imported=True
    )

    assert reason == "left in the download client: no imported entry is bound to it"
    assert payload.is_file()


def test_a_transfer_another_entry_is_still_downloading_is_left_with_its_data(
    pipeline: Pipeline,
) -> None:
    imported, payload, _library = _imported(pipeline)
    # A regrab of the same release re-adds the same torrent (ADR-0044).
    pipeline.acquisitions.add(
        replace(imported, id="", state=AcquisitionState.GRABBED, files=()), None
    )

    removed = pipeline.removal.remove(imported.id, delete_data=True, settled_transfer=True)

    assert removed.deleted_data is False
    assert removed.detached == (
        "left in the download client: another queue entry is still downloading it"
    )
    assert payload.is_file() and _transfer(pipeline, imported).is_file()


def test_a_removed_transfer_is_unbound_from_every_entry_that_shared_it(
    tmp_path: Path,
) -> None:
    events = EventBus()
    updated: list[AcquisitionUpdated] = []
    events.subscribe(AcquisitionUpdated, updated.append)
    pipeline = _build_pipeline(tmp_path, events=events)
    imported, _payload, _library = _imported(pipeline)
    earlier = pipeline.acquisitions.add(replace(imported, id=""), None)
    updated.clear()

    pipeline.removal.remove(imported.id, delete_data=True, settled_transfer=True)

    unbound = pipeline.service.get(earlier.id)
    assert unbound.handle is None and unbound.download_client == imported.download_client
    assert unbound.state is AcquisitionState.IMPORTED
    assert pipeline.service.history(earlier.id)[-1].message == (
        "removed from the download client with its data"
    )
    # Open views hear of it, so the new history line shows without a reload.
    # The entry being removed shares the transfer too, and is unbound first.
    assert sorted((event.record.id, event.record.handle) for event in updated) == sorted(
        [(imported.id, None), (earlier.id, None)]
    )


def test_a_transfer_the_client_no_longer_reports_finished_is_left_alone(
    pipeline: Pipeline,
) -> None:
    imported, _payload, library_file = _imported(pipeline)
    _transfer(pipeline, imported).unlink()

    removed = pipeline.removal.remove(imported.id, delete_data=True, settled_transfer=True)

    assert removed.deleted_data is False
    assert removed.detached == (
        "left in the download client: it is not finished (transfer is unknown)"
    )
    assert library_file.is_file()


# -- a failed entry ------------------------------------------------


def _failed(pipeline: Pipeline) -> tuple[AcquisitionRecord, Path]:
    """One movie whose finished download holds no video, and that download's file."""

    record = pipeline.service.start(LibraryTarget("movie", "blade-runner"), ("default",))
    payload = (pipeline.downloads / _RELEASE).rename(pipeline.downloads / "sample.exe")
    _transfer(pipeline, record).write_text(str(payload))
    failed = pipeline.imports.import_completed(record.id)
    assert failed.state is AcquisitionState.FAILED and failed.handle is not None
    return failed, payload


def test_removing_a_failed_entry_with_its_data_removes_its_transfer(pipeline: Pipeline) -> None:
    failed, payload = _failed(pipeline)

    removed = pipeline.removal.remove(failed.id, delete_data=True, settled_transfer=True)

    assert (removed.deleted_data, removed.detached) == (True, "")
    assert not payload.exists() and not _transfer(pipeline, failed).exists()


@pytest.mark.parametrize(("delete_data", "settled_transfer"), ((False, True), (True, False)))
def test_a_failed_transfer_is_left_alone_unless_the_native_surface_asks_for_its_data(
    pipeline: Pipeline, delete_data: bool, settled_transfer: bool
) -> None:
    failed, payload = _failed(pipeline)

    removed = pipeline.removal.remove(
        failed.id, delete_data=delete_data, settled_transfer=settled_transfer
    )

    assert (removed.deleted_data, removed.detached) == (False, "")
    assert payload.is_file() and _transfer(pipeline, failed).is_file()


def test_a_failed_entry_whose_transfer_failed_in_the_client_is_removed_with_its_data(
    pipeline: Pipeline,
) -> None:
    failed, payload = _failed(pipeline)
    # The client never finished it, as a torrent in error or a failed Usenet job.
    (pipeline.downloads / f"{failed.handle}.stalled").write_text("missing files")

    removed = pipeline.removal.remove(failed.id, delete_data=True, settled_transfer=True)

    assert (removed.deleted_data, removed.detached) == (True, "")
    assert not payload.exists()


def test_a_failed_transfer_that_lists_no_files_is_left_once_an_entry_sharing_it_imported(
    pipeline: Pipeline,
) -> None:
    failed, payload = _failed(pipeline)
    # An earlier grab of the same torrent imported from it, in the client's folder.
    earlier = pipeline.acquisitions.add(
        replace(failed, id="", state=AcquisitionState.IMPORTED), None
    )
    pipeline.files.record(
        ItemFile(
            None,
            failed.target,
            "default",
            str(payload),
            "bluray-1080p",
            acquisition_id=earlier.id,
        )
    )
    (pipeline.downloads / f"{failed.handle}.stalled").write_text("missing files")

    removed = pipeline.removal.remove(failed.id, delete_data=True, settled_transfer=True)

    assert removed.deleted_data is False
    assert removed.detached.startswith("left in the download client: it does not list")
    assert payload.is_file() and _transfer(pipeline, failed).is_file()


@pytest.mark.parametrize("named", (False, True))
def test_a_failed_transfer_that_lists_no_files_is_left_once_a_person_imported_from_it(
    pipeline: Pipeline, named: bool
) -> None:
    """The library file names no acquisition: imported by hand, or its entry was cleared."""

    failed, payload = _failed(pipeline)
    pipeline.files.record(ItemFile(None, failed.target, "default", str(payload), "bluray-1080p"))
    (pipeline.downloads / f"{failed.handle}.stalled").write_text("missing files")
    if named:
        (pipeline.downloads / f"{failed.handle}.names").write_text(payload.name.upper())

    removed = pipeline.removal.remove(failed.id, delete_data=True, settled_transfer=True)

    assert removed.deleted_data is False
    assert removed.detached == (
        f"left in the download client: its file {payload} is a library file"
        if named
        else "left in the download client: it does not list its files,"
        " and the library has a file for the same item"
    )
    assert payload.is_file() and _transfer(pipeline, failed).is_file()


def test_a_failed_transfer_named_in_another_titles_library_path_is_left(
    pipeline: Pipeline,
) -> None:
    """Imported in place by hand under another title, by a client that names no files."""

    failed, payload = _failed(pipeline)
    pipeline.files.record(
        ItemFile(None, LibraryTarget("tv", "babylon-5"), "s01e01", str(payload), "bluray-1080p")
    )
    (pipeline.downloads / f"{failed.handle}.stalled").write_text("missing files")
    (pipeline.downloads / f"{failed.handle}.named").write_text(payload.name)

    removed = pipeline.removal.remove(failed.id, delete_data=True, settled_transfer=True)

    assert removed.deleted_data is False
    assert removed.detached == f"left in the download client: its file {payload} is a library file"
    assert payload.is_file()


def test_a_failed_upgrade_whose_names_are_no_library_file_is_removed_with_its_data(
    pipeline: Pipeline,
) -> None:
    failed, payload = _failed(pipeline)
    held = pipeline.library_root / "Blade Runner (1982)" / "Blade Runner.mkv"
    pipeline.files.record(ItemFile(None, failed.target, "default", str(held), "hdtv-720p"))
    (pipeline.downloads / f"{failed.handle}.stalled").write_text("missing files")
    (pipeline.downloads / f"{failed.handle}.names").write_text(payload.name)

    removed = pipeline.removal.remove(failed.id, delete_data=True, settled_transfer=True)

    assert (removed.deleted_data, removed.detached) == (True, "")
    assert not payload.exists()


def test_a_client_that_fails_without_a_word_is_not_reported_as_having_deleted(
    pipeline: Pipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    failed, payload = _failed(pipeline)

    def times_out(*_args: object, **_kwargs: object) -> None:
        raise TimeoutError

    monkeypatch.setattr(pipeline.clients, "remove_download_with_timeout", times_out)

    removed = pipeline.removal.remove(failed.id, delete_data=True, settled_transfer=True)

    assert (removed.deleted_data, removed.detached) == (False, "TimeoutError")
    assert payload.is_file()


def test_a_failed_transfer_whose_file_is_the_library_file_is_left_with_its_data(
    pipeline: Pipeline,
) -> None:
    failed, payload = _failed(pipeline)
    pipeline.files.record(ItemFile(None, failed.target, "default", str(payload), "bluray-1080p"))

    removed = pipeline.removal.remove(failed.id, delete_data=True, settled_transfer=True)

    assert removed.deleted_data is False
    assert removed.detached == (
        f"left in the download client: its file {payload} is a library file"
    )
    assert payload.is_file()


def test_a_failed_transfer_the_client_no_longer_has_is_not_reported_deleted(
    pipeline: Pipeline,
) -> None:
    failed, _payload = _failed(pipeline)
    _transfer(pipeline, failed).unlink()

    removed = pipeline.removal.remove(failed.id, delete_data=True, settled_transfer=True)

    assert (removed.deleted_data, removed.detached) == (
        False,
        "the download client no longer has it",
    )


# -- the surfaces that ask -------------------------------------------------


def _imported_through(client: TestClient, tmp_path: Path) -> tuple[str, Path]:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    imported = _runtime(client).imports.import_completed(grabbed["id"])
    assert imported.state is AcquisitionState.IMPORTED, imported.message
    return grabbed["id"], next((tmp_path / "downloads").glob("*.mkv"))


def test_an_imported_row_reads_whether_its_transfer_is_still_seeding(
    client: TestClient, tmp_path: Path
) -> None:
    acquisition, _payload = _imported_through(client, tmp_path)
    handle = _runtime(client).acquisitions.get(acquisition).handle

    finished = client.get(f"/api/v1/acquisitions/{acquisition}/download", headers=HEADERS)
    (tmp_path / "downloads" / f"{handle}.seeding").touch()
    seeding = client.get(f"/api/v1/acquisitions/{acquisition}/download", headers=HEADERS)

    assert finished.status_code == 200, finished.text
    assert (finished.json()["available"], finished.json()["state"]) == (True, "completed")
    assert finished.json()["seed_goal_met"] is True
    assert seeding.json()["seed_goal_met"] is False


def test_the_native_remove_deletes_an_imported_transfer_with_its_data_while_it_seeds(
    client: TestClient, tmp_path: Path
) -> None:
    acquisition, payload = _imported_through(client, tmp_path)
    handle = _runtime(client).acquisitions.get(acquisition).handle
    # Still seeding: the dialog warns, and the removal is the person's call.
    (tmp_path / "downloads" / f"{handle}.seeding").touch()

    removed = client.delete(
        f"/api/v1/acquisitions/{acquisition}", headers=HEADERS, params={"delete_data": "true"}
    )

    assert removed.status_code == 200, removed.text
    assert (removed.json()["deleted_data"], removed.json()["detached"]) == (True, "")
    assert not payload.exists()


@pytest.mark.parametrize("block", (False, True))
def test_the_native_surfaces_delete_a_failed_transfer_with_its_data(
    client: TestClient, tmp_path: Path, block: bool
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    acquisition = _search(client, target, items)["id"]
    payload = next((tmp_path / "downloads").glob("*.mkv"))
    handle = _runtime(client).acquisitions.get(acquisition).handle
    renamed = payload.rename(payload.with_suffix(".exe"))
    (tmp_path / "downloads" / f"{handle}.transfer").write_text(str(renamed))
    assert _runtime(client).imports.import_completed(acquisition).state is AcquisitionState.FAILED

    if block:
        answer = _block(client, acquisition, remove=True, delete_data=True)["outcomes"][0]
    else:
        answer = client.delete(
            f"/api/v1/acquisitions/{acquisition}", headers=HEADERS, params={"delete_data": "true"}
        ).json()

    assert (answer["removed"], answer["deleted_data"], answer["detached"]) == (True, True, "")
    assert not renamed.exists()


def test_the_native_block_with_removal_deletes_an_imported_transfer(
    client: TestClient, tmp_path: Path
) -> None:
    acquisition, _payload = _imported_through(client, tmp_path)
    removals = _client_removals(client)

    outcome = _block(client, acquisition, remove=True, delete_data=True)["outcomes"][0]

    assert (outcome["removed"], outcome["deleted_data"], outcome["detached"]) == (True, True, "")
    # The recorder stands in for the client's removal, so it only counts the call.
    assert removals == [True]


@pytest.mark.parametrize("blocklist", ["true", "false"])
def test_the_compat_queue_never_reaches_an_imported_transfer(
    client: TestClient, tmp_path: Path, blocklist: str
) -> None:
    acquisition, payload = _imported_through(client, tmp_path)
    removals = _client_removals(client)

    removed = client.delete(
        f"/radarr/api/v3/queue/{acquisition}",
        headers=HEADERS,
        params={"removeFromClient": "true", "blocklist": blocklist, "skipRedownload": "true"},
    )

    assert removed.status_code in {200, 404}, removed.text
    assert removals == []
    assert payload.is_file()


def _book(pipeline: Pipeline, *names: str) -> list[Path]:
    """A multi-part item of another title, in the library."""

    folder = pipeline.library_root / "Book"
    folder.mkdir(parents=True)
    chapters = [folder / name for name in names]
    for chapter in chapters:
        chapter.write_bytes(b"chapter")
    parts = tuple(ItemFilePart(str(path), position=index) for index, path in enumerate(chapters))
    path, size = header_of(parts)
    pipeline.files.record(
        ItemFile(
            None, LibraryTarget("book", "book"), "main", path, "unknown", size=size, parts=parts
        )
    )
    return chapters


@pytest.mark.parametrize("telemetry", ("names", "named", "listed", "alias"))
def test_acquisition_removal_protects_transfer_linked_only_via_secondary_part_across_all_three_paths(
    pipeline: Pipeline, tmp_path: Path, telemetry: str
) -> None:
    failed, payload = _failed(pipeline)
    _first, chapter = _book(pipeline, "01.mp3", "39.mp3")
    reported = chapter
    if telemetry == "alias":
        (tmp_path / "other-mount").symlink_to(chapter.parent, target_is_directory=True)
        reported = tmp_path / "other-mount" / chapter.name
    if telemetry in ("listed", "alias"):
        _transfer(pipeline, failed).write_text(str(reported))
    else:
        # The client lists no files, only what the transfer or its files are called.
        (pipeline.downloads / f"{failed.handle}.stalled").write_text("missing files")
        value = chapter.name if telemetry == "names" else chapter.parent.name
        (pipeline.downloads / f"{failed.handle}.{telemetry}").write_text(value)

    removed = pipeline.removal.remove(failed.id, delete_data=True, settled_transfer=True)

    # By the transfer's folder name alone, the first chapter is as good as any.
    held = _first if telemetry == "named" else reported
    assert removed.deleted_data is False
    assert removed.detached == f"left in the download client: its file {held} is a library file"
    assert chapter.is_file() and payload.is_file() and _transfer(pipeline, failed).is_file()
    # What the unused-transfer check compares every transfer's files against.
    assert str(chapter) in pipeline.removal.library_paths()
