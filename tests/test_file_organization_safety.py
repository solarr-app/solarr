"""Adversarial filesystem and restart checks for file organization.

The primary feature tests own ordinary preview/apply behavior.  These checks
attack the boundaries where a path can change independently of SQLite and
assert both the bytes left on disk and the complete grouped ItemFile state.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

import solarr.file_organization
import solarr.manual_import
from solarr.api import create_app
from solarr.files import ItemFile
from solarr.media import LibraryTarget
from solarr.storage import (
    FileOrganizationStore,
    ItemFileStore,
    RootFolder,
    RootFolderStore,
    TargetDetails,
    TargetDetailStore,
    create_library_engine,
)
from solarr.storage.schema import FileOrganizationEntryRow

HEADERS = {"X-Api-Key": "api-secret"}
TARGET = LibraryTarget("tv", "show")
ITEMS = ("s01e01", "s01e02")
SERIES: dict[str, Any] = {
    "key": TARGET.key,
    "title": "Show Name",
    "episodes": [
        {"key": ITEMS[0], "season": 1, "number": 1},
        {"key": ITEMS[1], "season": 1, "number": 2},
        {"key": "s01e03", "season": 1, "number": 3},
    ],
}


@dataclass(slots=True)
class SafetyHost:
    database: Path
    library: Path
    target: Path
    source: Path

    @classmethod
    def create(cls, root: Path) -> SafetyHost:
        library = root / "library"
        target = library / "Show Name"
        source = target / "Legacy Show Name.mkv"
        library.mkdir()
        return cls(root / "library.db", library, target, source)

    def start(self) -> TestClient:
        return TestClient(create_app(self.database, "api-secret", library_root=self.library))

    def seed(
        self, client: TestClient, content: bytes = b"managed episode pack"
    ) -> tuple[ItemFile, ...]:
        created = client.post("/api/v1/series", headers=HEADERS, json=SERIES)
        assert created.status_code == 200, created.text
        self.target.mkdir(parents=True)
        self.source.write_bytes(content)
        engine = create_library_engine(self.database)
        try:
            RootFolderStore(engine).add(RootFolder(None, str(self.library)))
            TargetDetailStore(engine).record(
                TargetDetails(TARGET, path=str(self.target), root_folder=str(self.library))
            )
            files = ItemFileStore(engine)
            for item in ITEMS:
                files.record(
                    ItemFile(
                        None,
                        TARGET,
                        item,
                        str(self.source),
                        "unknown",
                        size=len(content),
                        release_title=self.source.name,
                    )
                )
            return files.list(TARGET)
        finally:
            engine.dispose()

    def records(self) -> tuple[ItemFile, ...]:
        engine = create_library_engine(self.database)
        try:
            return ItemFileStore(engine).list(TARGET)
        finally:
            engine.dispose()


@pytest.fixture
def host(tmp_path: Path) -> SafetyHost:
    return SafetyHost.create(tmp_path)


def _preview(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/v1/file-organization/preview",
        headers=HEADERS,
        json={"target": {"owner": TARGET.owner, "key": TARGET.key}},
    )
    assert response.status_code == 200, response.text
    operation = response.json()
    [entry] = operation["entries"]
    assert entry["status"] == "ready", operation
    assert entry["item_keys"] == list(ITEMS)
    return operation


def _apply(client: TestClient, operation: dict[str, Any]) -> dict[str, Any]:
    response = client.post(
        f"/api/v1/file-organization/{operation['id']}/apply",
        headers=HEADERS,
        json={"entry_ids": [operation["entries"][0]["id"]]},
    )
    assert response.status_code == 202, response.text
    return response.json()


def _operation(client: TestClient, identifier: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/file-organization/{identifier}", headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def _terminal(client: TestClient, identifier: str, timeout: float = 5.0) -> dict[str, Any]:
    deadline = monotonic() + timeout
    while True:
        operation = _operation(client, identifier)
        if operation["state"] not in {"queued", "running"}:
            return operation
        if monotonic() >= deadline:
            raise AssertionError(f"file organization did not finish: {operation}")
        sleep(0.01)


def _assert_grouped_records(
    host: SafetyHost, expected_path: Path, original: tuple[ItemFile, ...]
) -> None:
    records = host.records()
    assert tuple(record.id for record in records) == tuple(record.id for record in original)
    assert tuple(record.item_key for record in records) == ITEMS
    assert {record.path for record in records} == {str(expected_path)}
    assert tuple(record.quality for record in records) == tuple(
        record.quality for record in original
    )
    assert tuple(record.release_title for record in records) == tuple(
        record.release_title for record in original
    )


def test_apply_refuses_a_new_same_target_record_at_the_frozen_source(
    host: SafetyHost,
) -> None:
    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        engine = create_library_engine(host.database)
        try:
            late = ItemFileStore(engine).record(
                ItemFile(
                    None,
                    TARGET,
                    "s01e03",
                    str(host.source),
                    "unknown",
                    size=host.source.stat().st_size,
                    release_title=host.source.name,
                )
            )
        finally:
            engine.dispose()
        _apply(client, operation)
        finished = _terminal(client, operation["id"])

    assert finished["state"] == "partial"
    assert finished["entries"][0]["status"] == "failed"
    assert host.source.read_bytes() == b"managed episode pack"
    assert not destination.exists()
    records = host.records()
    assert tuple(record.id for record in records) == (
        *(record.id for record in original),
        late.id,
    )
    assert {record.path for record in records} == {str(host.source)}


def test_source_swap_during_link_preserves_ambiguous_names_without_recording_them(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    replacement = b"external replacement"
    original_link = os.link
    swapped = False

    def swap_then_link(
        source: str,
        destination: str,
        *,
        src_dir_fd: int | None = None,
        dst_dir_fd: int | None = None,
        follow_symlinks: bool = True,
    ) -> None:
        nonlocal swapped
        if not swapped and source == host.source.name and src_dir_fd is not None:
            swapped = True
            os.unlink(source, dir_fd=src_dir_fd)
            descriptor = os.open(
                source,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o644,
                dir_fd=src_dir_fd,
            )
            try:
                os.write(descriptor, replacement)
            finally:
                os.close(descriptor)
        original_link(
            source,
            destination,
            src_dir_fd=src_dir_fd,
            dst_dir_fd=dst_dir_fd,
            follow_symlinks=follow_symlinks,
        )

    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(solarr.file_organization.os, "link", swap_then_link)
        _apply(client, operation)
        finished = _terminal(client, operation["id"])

    assert swapped
    assert finished["state"] == "partial"
    assert finished["entries"][0]["status"] == "failed"
    assert host.source.read_bytes() == replacement
    assert destination.read_bytes() == replacement
    _assert_grouped_records(host, host.source, original)


def test_source_swap_after_record_commit_preserves_both_the_managed_bytes_and_intruder(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    managed = b"managed episode pack"
    replacement = b"external replacement after commit"
    original_unlink = solarr.file_organization._unlink_no_follow
    swapped = False

    def swap_before_unlink(path: Path, identity: solarr.file_organization.FileIdentity) -> None:
        nonlocal swapped
        if not swapped and path == host.source:
            swapped = True
            path.unlink()
            path.write_bytes(replacement)
        original_unlink(path, identity)

    with host.start() as client:
        original = host.seed(client, managed)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(solarr.file_organization, "_unlink_no_follow", swap_before_unlink)
        _apply(client, operation)
        finished = _terminal(client, operation["id"])

    assert swapped
    assert finished["state"] == "partial"
    assert finished["entries"][0]["status"] == "failed"
    assert destination.read_bytes() == managed
    assert host.source.read_bytes() == replacement
    _assert_grouped_records(host, destination, original)


def test_organizing_one_name_preserves_an_external_hardlink(
    host: SafetyHost,
) -> None:
    with host.start() as client:
        original = host.seed(client)
        external = host.library.parent / "seeding-copy.mkv"
        external.hardlink_to(host.source)
        source_inode = host.source.stat().st_ino
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        _apply(client, operation)
        finished = _terminal(client, operation["id"])

    assert finished["state"] == "completed"
    assert not host.source.exists()
    assert destination.read_bytes() == b"managed episode pack"
    assert external.read_bytes() == b"managed episode pack"
    assert destination.stat().st_ino == source_inode == external.stat().st_ino
    _assert_grouped_records(host, destination, original)


@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses directory read permission")
def test_organizing_below_a_search_only_ancestor(host: SafetyHost, tmp_path: Path) -> None:
    # Shared hosts mark a parent such as `/home10` `--x`: reachable, not listable.
    # Write stays on because the test database lives in the same directory.
    with host.start() as client:
        original = host.seed(client)
        tmp_path.chmod(0o300)
        try:
            operation = _preview(client)
            destination = Path(operation["entries"][0]["destination"])
            _apply(client, operation)
            finished = _terminal(client, operation["id"])
        finally:
            tmp_path.chmod(0o700)

    assert finished["state"] == "completed", finished
    assert not host.source.exists()
    assert destination.read_bytes() == b"managed episode pack"
    _assert_grouped_records(host, destination, original)


class _SimulatedProcessLoss(BaseException):
    pass


def test_restart_reconciles_publication_before_the_grouped_record_commit(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    published = Event()
    original_publish = solarr.file_organization._link_no_follow

    def publish_then_lose_process(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        published.set()
        raise _SimulatedProcessLoss

    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(solarr.file_organization, "_link_no_follow", publish_then_lose_process)
        _apply(client, operation)
        assert published.wait(30), "worker never reached publication"
        assert host.source.exists() and destination.exists()
        _assert_grouped_records(host, host.source, original)

    with host.start() as restarted:
        recovered = _operation(restarted, operation["id"])

    assert recovered["state"] == "completed"
    assert recovered["entries"][0]["status"] == "moved"
    assert not host.source.exists()
    assert destination.read_bytes() == b"managed episode pack"
    _assert_grouped_records(host, destination, original)


def _touch(path: Path) -> None:
    """What a tag editor or ``touch`` does to a published file: a new mtime."""

    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))


def test_a_destination_touched_before_cleanup_still_frees_the_old_name(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both names are one inode, so the edit shows through both."""

    original_publish = solarr.file_organization._link_no_follow

    def publish_then_edit(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        _touch(destination)

    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(solarr.file_organization, "_link_no_follow", publish_then_edit)
        _apply(client, operation)
        finished = _terminal(client, operation["id"])

    assert finished["state"] == "completed", finished
    assert finished["entries"][0]["status"] == "moved"
    assert not host.source.exists()
    assert destination.read_bytes() == b"managed episode pack"
    _assert_grouped_records(host, destination, original)


def test_restart_frees_the_old_name_of_a_destination_touched_while_down(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    published = Event()
    original_publish = solarr.file_organization._link_no_follow

    def publish_then_lose_process(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        published.set()
        raise _SimulatedProcessLoss

    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(solarr.file_organization, "_link_no_follow", publish_then_lose_process)
        _apply(client, operation)
        assert published.wait(30), "worker never reached publication"
    _touch(destination)

    with host.start() as restarted:
        recovered = _operation(restarted, operation["id"])

    assert recovered["state"] == "completed", recovered
    assert not host.source.exists()
    _assert_grouped_records(host, destination, original)


def test_a_destination_replaced_before_cleanup_keeps_the_old_name(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same-file rule's other side: another inode at the destination is refused."""

    original_publish = solarr.file_organization._link_no_follow

    def publish_then_replace(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        replacement = destination.with_name("replacement.tmp")
        replacement.write_bytes(b"managed episode pack")
        replacement.replace(destination)

    with host.start() as client:
        host.seed(client)
        operation = _preview(client)
        monkeypatch.setattr(solarr.file_organization, "_link_no_follow", publish_then_replace)
        _apply(client, operation)
        finished = _terminal(client, operation["id"])

    assert finished["entries"][0]["status"] == "failed"
    assert host.source.read_bytes() == b"managed episode pack"


def _journal(host: SafetyHost, operation_id: str) -> FileOrganizationStore:
    del operation_id
    return FileOrganizationStore(create_library_engine(host.database))


def test_a_repath_committed_at_restart_stays_committed_when_cleanup_fails(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed entry keeps the phase it reached, not the one read before."""

    published = Event()
    original_publish = solarr.file_organization._link_no_follow
    original_unlink = solarr.file_organization._unlink_no_follow

    def publish_then_lose_process(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        published.set()
        raise _SimulatedProcessLoss

    def refuse_unlink(path: Path, identity: solarr.file_organization.FileIdentity) -> None:
        # As the real one starts: what precedes the effect is durable.
        solarr.file_organization.commit_pending()
        raise PermissionError(f"cannot unlink {path}")

    with host.start() as client:
        host.seed(client)
        operation = _preview(client)
        monkeypatch.setattr(solarr.file_organization, "_link_no_follow", publish_then_lose_process)
        _apply(client, operation)
        assert published.wait(30), "worker never reached publication"
    monkeypatch.setattr(solarr.file_organization, "_unlink_no_follow", refuse_unlink)

    with host.start() as restarted:
        recovered = _operation(restarted, operation["id"])

    assert recovered["entries"][0]["status"] == "failed"
    [entry] = _journal(host, operation["id"]).get(operation["id"]).entries
    assert entry.phase == "recorded"

    # A row an earlier recovery wrote back to publishing (in an earlier version), its
    # records already at the destination: a retry still completes it.
    with create_library_engine(host.database).begin() as connection:
        connection.execute(update(FileOrganizationEntryRow).values(phase="publishing"))
    monkeypatch.setattr(solarr.file_organization, "_unlink_no_follow", original_unlink)
    with host.start() as client:
        response = client.post(
            f"/api/v1/file-organization/{operation['id']}/retry", headers=HEADERS
        )
        assert response.status_code == 202, response.text
        retried = _terminal(client, operation["id"])
    assert retried["entries"][0]["status"] == "moved", retried
    assert not Path(entry.source).exists()


def test_the_journal_refuses_a_phase_or_state_out_of_order(host: SafetyHost) -> None:
    with host.start() as client:
        host.seed(client)
        operation = _preview(client)
    journal = _journal(host, operation["id"])
    [entry] = journal.get(operation["id"]).entries
    assert entry.phase == "planned"

    with pytest.raises(ValueError, match="planned; it cannot be recorded"):
        journal.commit_repath(operation["id"], entry.id)
    with pytest.raises(ValueError, match="planned; it cannot be completed"):
        journal.complete_entry(operation["id"], entry.id, "organized")
    with pytest.raises(ValueError, match="previewed; it cannot be running"):
        journal.mark_running(operation["id"])
    with pytest.raises(ValueError, match="previewed; it cannot be completed"):
        journal.finish(operation["id"], "completed")
    journal.mark_publishing(operation["id"], entry.id)
    journal.fail_entry(operation["id"], entry.id, "link refused")
    [failed] = journal.get(operation["id"]).entries
    assert (failed.status, failed.phase) == ("failed", "publishing")
    with pytest.raises(ValueError, match="publishing; it cannot be completed"):
        journal.complete_entry(operation["id"], entry.id, "organized")


def test_target_removal_waits_for_publication_and_grouped_record_commit(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = Event()
    release = Event()
    original_publish = solarr.file_organization._link_no_follow

    def paused_publish(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.file_organization.FileIdentity,
    ) -> None:
        entered.set()
        assert release.wait(30), "test did not release publication"
        original_publish(source, destination, target_root, identity)

    with host.start() as client:
        host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(solarr.file_organization, "_link_no_follow", paused_publish)
        _apply(client, operation)
        assert entered.wait(30), "worker never reached publication"
        with ThreadPoolExecutor(max_workers=1) as executor:
            removal = executor.submit(
                client.delete,
                f"/api/v1/series/{TARGET.key}",
                headers=HEADERS,
            )
            sleep(0.05)
            assert not removal.done(), "target removal interleaved with file publication"
            release.set()
            answer = removal.result(timeout=5)
        assert answer.status_code == 200, answer.text
        finished = _terminal(client, operation["id"])

    assert finished["state"] == "completed"
    assert not host.source.exists()
    assert destination.read_bytes() == b"managed episode pack"
    assert host.records() == ()


def test_manual_import_publication_waits_for_organization_record_commit(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    organizer_entered = Event()
    release_organizer = Event()
    import_staged = Event()
    original_publish = solarr.file_organization._link_no_follow
    original_stage = solarr.manual_import._stage

    def paused_publish(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.file_organization.FileIdentity,
    ) -> None:
        organizer_entered.set()
        assert release_organizer.wait(30), "test did not release organization"
        original_publish(source, destination, target_root, identity)

    def observed_stage(source: Path, destination: Path) -> Path:
        staged = original_stage(source, destination)
        import_staged.set()
        return staged

    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)
        organized = Path(operation["entries"][0]["destination"])
        incoming = host.library.parent / "incoming"
        incoming.mkdir()
        candidate = incoming / "third.mkv"
        candidate.write_bytes(b"third episode")
        monkeypatch.setattr(solarr.file_organization, "_link_no_follow", paused_publish)
        monkeypatch.setattr(solarr.manual_import, "_stage", observed_stage)
        _apply(client, operation)
        assert organizer_entered.wait(30), "worker never reached publication"
        with ThreadPoolExecutor(max_workers=1) as executor:
            importing = executor.submit(
                client.post,
                "/api/v1/manual-import",
                headers=HEADERS,
                json={
                    "folder": str(incoming),
                    "files": [
                        {
                            "path": candidate.name,
                            "target": f"{TARGET.owner}/{TARGET.key}",
                            "item_keys": ["s01e03"],
                        }
                    ],
                },
            )
            assert import_staged.wait(30), "manual import never finished staging"
            assert not importing.done(), "manual import published outside the write barrier"
            release_organizer.set()
            imported = importing.result(timeout=5)
        assert imported.status_code == 200, imported.text
        assert imported.json()["imported"] == 1, imported.text
        finished = _terminal(client, operation["id"])

    assert finished["state"] == "completed"
    assert candidate.read_bytes() == b"third episode"
    assert organized.read_bytes() == b"managed episode pack"
    records = host.records()
    assert tuple(record.id for record in records[:2]) == tuple(record.id for record in original)
    assert {record.path for record in records[:2]} == {str(organized)}
    [third] = [record for record in records if record.item_key == "s01e03"]
    assert Path(third.path).read_bytes() == b"third episode"
