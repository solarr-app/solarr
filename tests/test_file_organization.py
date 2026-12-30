"""Primary native API behavior for managed-file organization."""

from __future__ import annotations

import errno
from pathlib import Path
from threading import Event
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import solarr.library.file_organization
from solarr.events import ItemFileChanged
from solarr.files.records import ItemFile
from solarr.media import LibraryTarget
from solarr.storage.database import create_library_engine
from solarr.storage.details import TargetDetails, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolderStore
from solarr.storage.naming import NamingSettingsStore
from solarr.storage.projection import CompatResourceStore
from tests.conftest import allow_writes, refuse_writes

from .test_file_organization_safety import (
    HEADERS,
    ITEMS,
    TARGET,
    SafetyHost,
    _apply,
    _operation,
    _preview,
    _terminal,
)


def _add_third(host: SafetyHost, content: bytes = b"third") -> tuple[Path, ItemFile]:
    source = host.target / "Legacy Third.mkv"
    source.write_bytes(content)
    engine = create_library_engine(host.database)
    try:
        record = ItemFileStore(engine).record(
            ItemFile(
                None,
                TARGET,
                "s01e03",
                str(source),
                "unknown",
                size=len(content),
                release_title=source.name,
            )
        )
    finally:
        engine.dispose()
    return source, record


def _preview_response(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/v1/file-organization/preview",
        headers=HEADERS,
        json={"target": {"owner": TARGET.owner, "key": TARGET.key}},
    )
    assert response.status_code == 200, response.text
    return cast(dict[str, Any], response.json())


def test_approval_is_persisted_idempotently_and_changed_selection_conflicts(
    tmp_path: Path,
) -> None:
    host = SafetyHost.create(tmp_path)
    with host.start() as client:
        host.seed(client)
        unselected_source, _ = _add_third(host)
        operation = _preview_response(client)
        ready = [entry for entry in operation["entries"] if entry["status"] == "ready"]
        assert len(ready) == 2
        selected = [ready[0]["id"]]

        first = client.post(
            f"/api/v1/file-organization/{operation['id']}/apply",
            headers=HEADERS,
            json={"entry_ids": selected},
        )
        assert first.status_code == 202, first.text
        repeated = client.post(
            f"/api/v1/file-organization/{operation['id']}/apply",
            headers=HEADERS,
            json={"entry_ids": selected},
        )
        assert repeated.status_code == 202, repeated.text
        changed = client.post(
            f"/api/v1/file-organization/{operation['id']}/apply",
            headers=HEADERS,
            json={"entry_ids": [ready[1]["id"]]},
        )
        assert changed.status_code == 409, changed.text
        finished = _terminal(client, operation["id"])
        listed = client.get(
            "/api/v1/file-organization",
            headers=HEADERS,
            params={"owner": TARGET.owner, "key": TARGET.key},
        )

    assert finished["state"] == "completed"
    assert finished["selected_entry_ids"] == selected
    assert listed.status_code == 200, listed.text
    assert listed.json()["operations"][0]["id"] == operation["id"]
    assert unselected_source.read_bytes() == b"third"


def test_preview_reports_unchanged_collision_and_converging_destinations(tmp_path: Path) -> None:
    host = SafetyHost.create(tmp_path)
    with host.start() as client:
        original = host.seed(client)
        first = _preview(client)
        destination = Path(first["entries"][0]["destination"])
        destination.parent.mkdir(parents=True)
        host.source.replace(destination)
        engine = create_library_engine(host.database)
        try:
            files = ItemFileStore(engine)
            for record in original:
                files.record(
                    ItemFile(
                        record.id,
                        record.target,
                        record.item_key,
                        str(destination),
                        record.quality,
                        record.revision,
                        record.size,
                        record.format_score,
                        record.release_title,
                        record.acquisition_id,
                    )
                )
        finally:
            engine.dispose()
        unchanged = _preview_response(client)["entries"][0]
        assert unchanged["status"] == "unchanged"
        assert unchanged["destination"] == str(destination)

    collision_root = tmp_path / "collision"
    collision_root.mkdir()
    collision_host = SafetyHost.create(collision_root)
    with collision_host.start() as client:
        collision_host.seed(client)
        first = _preview(client)
        collision = Path(first["entries"][0]["destination"])
        collision.parent.mkdir(parents=True)
        collision.write_bytes(b"occupied")
        blocked = _preview_response(client)["entries"][0]
        assert blocked["status"] == "blocked"
        assert blocked["destination"] == str(collision)
        assert "exists" in blocked["message"]

    convergence_root = tmp_path / "convergence"
    convergence_root.mkdir()
    convergence_host = SafetyHost.create(convergence_root)
    with convergence_host.start() as client:
        convergence_host.seed(client)
        _add_third(convergence_host)
        # The API refuses a scheme without episode numbers; one stored before that
        # rule, or by hand, still names every file alike.
        engine = create_library_engine(convergence_host.database)
        try:
            NamingSettingsStore(engine).replace("tv", {"standard_episode": "shared"})
        finally:
            engine.dispose()
        converged = _preview_response(client)
        assert [entry["status"] for entry in converged["entries"]] == [
            "blocked",
            "blocked",
        ]
        (destination,) = {entry["destination"] for entry in converged["entries"]}
        assert Path(destination).stem == "shared"


def test_a_file_another_title_also_records_is_not_organized(tmp_path: Path) -> None:
    """Moving it would leave the other title's record naming a missing path."""

    host = SafetyHost.create(tmp_path)
    with host.start() as client:
        host.seed(client)
        assert _preview_response(client)["entries"][0]["status"] == "ready"
        other = LibraryTarget("movie", "other-title")
        engine = create_library_engine(host.database)
        try:
            ItemFileStore(engine).record(
                ItemFile(None, other, "default", str(host.source), "unknown")
            )
        finally:
            engine.dispose()

        blocked = _preview_response(client)["entries"][0]

        assert blocked["status"] == "blocked"
        assert "recorded by another target" in blocked["message"]
        assert host.source.exists()


def test_cross_filesystem_and_symlink_sources_fail_without_changing_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = SafetyHost.create(tmp_path)
    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)

        original_link = solarr.library.file_organization._link_no_follow
        fail_once = True

        def cross_device_once(
            source: Path,
            destination: Path,
            target_root: Path,
            identity: solarr.library.file_organization.FileIdentity,
        ) -> None:
            nonlocal fail_once
            if fail_once:
                fail_once = False
                raise OSError(errno.EXDEV, "cross-device link")
            original_link(source, destination, target_root, identity)

        monkeypatch.setattr(solarr.library.file_organization, "_link_no_follow", cross_device_once)
        _apply(client, operation)
        failed = _terminal(client, operation["id"])
        assert failed["state"] == "partial"
        assert "another filesystem" in failed["entries"][0]["message"]
        assert host.source.read_bytes() == b"managed episode pack"
        assert tuple((row.id, row.path) for row in host.records()) == tuple(
            (row.id, row.path) for row in original
        )
        retried = client.post(f"/api/v1/file-organization/{operation['id']}/retry", headers=HEADERS)
        assert retried.status_code == 202, retried.text
        recovered = _terminal(client, operation["id"])
    assert recovered["state"] == "completed"

    symlink_root = tmp_path / "symlink"
    symlink_root.mkdir()
    symlink_host = SafetyHost.create(symlink_root)
    with symlink_host.start() as client:
        symlink_host.seed(client)
        outside = symlink_host.library.parent / "outside.mkv"
        outside.write_bytes(b"outside")
        symlink_host.source.unlink()
        symlink_host.source.symlink_to(outside)
        blocked = _preview_response(client)["entries"][0]
    assert blocked["status"] == "blocked"
    assert blocked["destination"] is None
    assert outside.read_bytes() == b"outside"


def test_target_folder_change_and_frozen_retry_preserve_identity_and_compat_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    moved_root = tmp_path / "moved-target"
    moved_root.mkdir()
    moved_host = SafetyHost.create(moved_root)
    with moved_host.start() as client:
        moved_host.seed(client)
        operation = _preview(client)
        engine = create_library_engine(moved_host.database)
        try:
            TargetDetailStore(engine).record(
                TargetDetails(
                    TARGET,
                    path=str(moved_host.library / "Different Folder"),
                    root_folder=str(moved_host.library),
                )
            )
        finally:
            engine.dispose()
        _apply(client, operation)
        changed = _terminal(client, operation["id"])
    assert changed["state"] == "partial"
    assert "folder or root changed" in changed["entries"][0]["message"]
    assert moved_host.source.exists()

    removed_root = tmp_path / "removed-root"
    removed_root.mkdir()
    root_host = SafetyHost.create(removed_root)
    with root_host.start() as client:
        root_host.seed(client)
        operation = _preview(client)
        engine = create_library_engine(root_host.database)
        try:
            RootFolderStore(engine).remove(str(root_host.library))
        finally:
            engine.dispose()
        _apply(client, operation)
        removed = _terminal(client, operation["id"])
    assert removed["state"] == "partial"
    assert "folder or root changed" in removed["entries"][0]["message"]
    assert root_host.source.exists()

    outside_root = tmp_path / "outside-root"
    outside_root.mkdir()
    outside_host = SafetyHost.create(outside_root)
    with outside_host.start() as client:
        outside_host.seed(client)
        engine = create_library_engine(outside_host.database)
        try:
            TargetDetailStore(engine).record(
                TargetDetails(
                    TARGET,
                    path=str(outside_host.library.parent / "outside"),
                    root_folder=str(outside_host.library),
                )
            )
        finally:
            engine.dispose()
        response = client.post(
            "/api/v1/file-organization/preview",
            headers=HEADERS,
            json={"target": {"owner": TARGET.owner, "key": TARGET.key}},
        )
    assert response.status_code == 422, response.text
    assert "outside the target folder" in response.text

    retry_root = tmp_path / "retry"
    retry_root.mkdir()
    host = SafetyHost.create(retry_root)
    original_unlink = solarr.library.file_organization._unlink_no_follow
    fail_once = True

    def interrupted_unlink(
        path: Path, identity: solarr.library.file_organization.FileIdentity
    ) -> None:
        nonlocal fail_once
        if fail_once:
            fail_once = False
            raise OSError(errno.EIO, "simulated cleanup interruption")
        original_unlink(path, identity)

    with host.start() as client:
        original = host.seed(client)
        engine = create_library_engine(host.database)
        try:
            compat = CompatResourceStore(engine)
            before = tuple(
                compat.remote_id("sonarr", "episodeFile", f"tv/show/{item}") for item in ITEMS
            )
            assert all(value is not None for value in before)
        finally:
            engine.dispose()
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(
            solarr.library.file_organization, "_unlink_no_follow", interrupted_unlink
        )
        _apply(client, operation)
        partial = _terminal(client, operation["id"])
        assert partial["state"] == "partial"
        assert host.source.exists() and destination.exists()

        renamed = client.put(
            "/api/v1/naming/tv",
            headers=HEADERS,
            json={"values": {"standard_episode": "changed-S{season:00}E{episode:00}"}},
        )
        assert renamed.status_code == 200, renamed.text
        retry = client.post(f"/api/v1/file-organization/{operation['id']}/retry", headers=HEADERS)
        assert retry.status_code == 202, retry.text
        completed = _terminal(client, operation["id"])

    assert completed["state"] == "completed"
    assert not host.source.exists()
    assert destination.read_bytes() == b"managed episode pack"
    records = host.records()
    assert tuple(row.id for row in records) == tuple(row.id for row in original)
    assert {row.path for row in records} == {str(destination)}
    engine = create_library_engine(host.database)
    try:
        compat = CompatResourceStore(engine)
        after = tuple(
            compat.remote_id("sonarr", "episodeFile", f"tv/show/{item}") for item in ITEMS
        )
    finally:
        engine.dispose()
    assert after == before


class _LostProcess(BaseException):
    pass


def test_startup_root_mismatch_preserves_phase_for_later_frozen_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = SafetyHost.create(tmp_path)
    attempted = Event()

    def lose_process(*_args: object, **_kwargs: object) -> None:
        attempted.set()
        raise _LostProcess

    with host.start() as client:
        host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(solarr.library.file_organization, "_link_no_follow", lose_process)
        _apply(client, operation)
        assert attempted.wait(30), "organization never entered publication"

    monkeypatch.undo()
    engine = create_library_engine(host.database)
    try:
        with engine.begin() as connection:
            connection.execute(
                # Only the stored path moves; the key the manifest froze stays.
                text("UPDATE root_folders SET path = :path WHERE folder_key = :key"),
                {
                    "path": str(host.library.parent / "temporarily-unavailable"),
                    "key": str(host.library),
                },
            )
    finally:
        engine.dispose()

    with host.start() as unavailable:
        interrupted = _operation(unavailable, operation["id"])
    assert interrupted["state"] == "interrupted"
    assert interrupted["entries"][0]["status"] == "failed"

    engine = create_library_engine(host.database)
    try:
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE root_folders SET path = :path WHERE folder_key = :key"),
                {"path": str(host.library), "key": str(host.library)},
            )
    finally:
        engine.dispose()

    with host.start() as recovered:
        retried = recovered.post(
            f"/api/v1/file-organization/{operation['id']}/retry", headers=HEADERS
        )
        assert retried.status_code == 202, retried.text
        completed = _terminal(recovered, operation["id"])
    assert completed["state"] == "completed"
    assert not host.source.exists()
    assert destination.read_bytes() == b"managed episode pack"


def test_a_moved_file_announces_each_item_it_holds(tmp_path: Path) -> None:
    host = SafetyHost.create(tmp_path)
    changed: list[ItemFileChanged] = []
    with host.start() as client:
        host.seed(client)
        cast(Any, client.app).state.runtime.events.subscribe(ItemFileChanged, changed.append)
        operation = _preview(client)
        _apply(client, operation)
        completed = _terminal(client, operation["id"])

    assert completed["state"] == "completed"
    assert changed == [ItemFileChanged(TARGET, item) for item in ITEMS]


def test_a_retry_that_moves_the_record_announces_each_item_it_holds(tmp_path: Path) -> None:
    host = SafetyHost.create(tmp_path)
    changed: list[ItemFileChanged] = []
    with host.start() as client:
        host.seed(client)
        cast(Any, client.app).state.runtime.events.subscribe(ItemFileChanged, changed.append)
        operation = _preview(client)
        # The new file is in place when the record of it fails to move, so nothing
        # has changed for a reader yet and the retry is what commits the new path.
        refuse_writes(host.database, "item_files", "database write failed")
        _apply(client, operation)
        assert _terminal(client, operation["id"])["state"] == "interrupted"
        assert changed == []

        allow_writes(host.database, "item_files")
        retried = client.post(f"/api/v1/file-organization/{operation['id']}/retry", headers=HEADERS)
        assert retried.status_code == 202, retried.text
        assert _terminal(client, operation["id"])["state"] == "completed"

    assert changed == [ItemFileChanged(TARGET, item) for item in ITEMS]


def test_unexpected_execution_error_terminates_domain_and_retry_recovers(tmp_path: Path) -> None:
    host = SafetyHost.create(tmp_path)
    with host.start() as client:
        host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        # The new file is in place when the record of it fails to move.
        refuse_writes(host.database, "item_files", "database write failed")
        accepted = _apply(client, operation)
        interrupted = _terminal(client, operation["id"])
        job = cast(Any, client.app).state.runtime.jobs.poll(accepted["job_id"], timeout=2)
        assert job.state.value == "failed"
        assert interrupted["state"] == "interrupted"
        assert interrupted["entries"][0]["status"] == "failed"
        assert destination.exists() and host.source.exists()

        allow_writes(host.database, "item_files")
        retried = client.post(f"/api/v1/file-organization/{operation['id']}/retry", headers=HEADERS)
        assert retried.status_code == 202, retried.text
        completed = _terminal(client, operation["id"])

    assert completed["state"] == "completed"
    assert not host.source.exists()
    assert destination.read_bytes() == b"managed episode pack"


def test_organize_single_file_with_multi_segment_target_folder_previews_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from collections.abc import Sequence
    from pathlib import PurePosixPath

    from solarr.media import (
        FileFacts,
        ImportLayout,
        ImportUnit,
        MediaItem,
        TvModule,
        UnitPart,
    )

    def classify(
        _module: TvModule, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]:
        del requested_items
        return tuple(ImportUnit((UnitPart(Path(name), "primary"),)) for name in files)

    def layout(
        _module: TvModule,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        file: FileFacts | None = None,
    ) -> ImportLayout:
        del items, unit, file
        return ImportLayout(
            PurePosixPath("Authors", "Frank Herbert", "Dune"),
            (PurePosixPath("Dune"),),
        )

    monkeypatch.setattr(TvModule, "classify_transfer", classify, raising=False)
    monkeypatch.setattr(TvModule, "unit_layout", layout, raising=False)
    monkeypatch.setattr(
        TvModule,
        "valid_probe",
        lambda _module, _facts: None,
        raising=False,
    )

    host = SafetyHost.create(tmp_path)
    nested_target = host.library / "Authors" / "Frank Herbert" / "Dune"
    filed = nested_target / "Dune.mkv"
    with host.start() as client:
        host.seed(client)
        nested_target.mkdir(parents=True)
        host.source.replace(filed)
        engine = create_library_engine(host.database)
        try:
            TargetDetailStore(engine).record(
                TargetDetails(TARGET, path=str(nested_target), root_folder=str(host.library))
            )
            files = ItemFileStore(engine)
            for existing in files.list(TARGET):
                files.record(
                    ItemFile(
                        existing.id,
                        existing.target,
                        existing.item_key,
                        str(filed),
                        existing.quality,
                        existing.revision,
                        existing.size,
                        existing.format_score,
                        existing.release_title,
                        existing.acquisition_id,
                    )
                )
        finally:
            engine.dispose()

        preview = _preview_response(client)

    assert len(preview["entries"]) == 1
    entry = preview["entries"][0]
    assert entry["status"] == "unchanged"
    assert entry["destination"] == str(filed)
