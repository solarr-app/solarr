"""Adversarial filesystem and restart checks for file organization.

The primary feature tests own ordinary preview/apply behavior.  These checks
attack the boundaries where a path can change independently of SQLite and
assert both the bytes left on disk and the complete grouped ItemFile state.
"""

from __future__ import annotations

import errno
import os
import sqlite3
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.exc import DatabaseError

import solarr.imports.manual
import solarr.library.file_organization
from solarr.api.app import create_app
from solarr.files.records import ItemFile, ItemFilePart, header_of
from solarr.library.file_organization import ManagedLocation, OrganizationEntry
from solarr.media import LibraryTarget
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.details import TargetDetails, TargetDetailStore
from solarr.storage.file_organization import FileOrganizationStore
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.schema import FileOrganizationEntryRow

from .conftest import allow_writes, downgrade_to, refuse_writes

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
        monkeypatch.setattr(solarr.library.file_organization.os, "link", swap_then_link)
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
    original_unlink = solarr.library.file_organization._unlink_no_follow
    swapped = False

    def swap_before_unlink(
        path: Path, identity: solarr.library.file_organization.FileIdentity
    ) -> None:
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
        monkeypatch.setattr(
            solarr.library.file_organization, "_unlink_no_follow", swap_before_unlink
        )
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
    original_publish = solarr.library.file_organization._link_no_follow

    def publish_then_lose_process(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.library.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        published.set()
        raise _SimulatedProcessLoss

    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(
            solarr.library.file_organization, "_link_no_follow", publish_then_lose_process
        )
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

    original_publish = solarr.library.file_organization._link_no_follow

    def publish_then_edit(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.library.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        _touch(destination)

    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(solarr.library.file_organization, "_link_no_follow", publish_then_edit)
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
    original_publish = solarr.library.file_organization._link_no_follow

    def publish_then_lose_process(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.library.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        published.set()
        raise _SimulatedProcessLoss

    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(
            solarr.library.file_organization, "_link_no_follow", publish_then_lose_process
        )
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

    original_publish = solarr.library.file_organization._link_no_follow

    def publish_then_replace(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.library.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        replacement = destination.with_name("replacement.tmp")
        replacement.write_bytes(b"managed episode pack")
        replacement.replace(destination)

    with host.start() as client:
        host.seed(client)
        operation = _preview(client)
        monkeypatch.setattr(
            solarr.library.file_organization, "_link_no_follow", publish_then_replace
        )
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
    original_publish = solarr.library.file_organization._link_no_follow
    original_unlink = solarr.library.file_organization._unlink_no_follow

    def publish_then_lose_process(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.library.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        published.set()
        raise _SimulatedProcessLoss

    def refuse_unlink(path: Path, identity: solarr.library.file_organization.FileIdentity) -> None:
        # As the real one starts: what precedes the effect is durable.
        solarr.library.file_organization.commit_pending()
        raise PermissionError(f"cannot unlink {path}")

    with host.start() as client:
        host.seed(client)
        operation = _preview(client)
        monkeypatch.setattr(
            solarr.library.file_organization, "_link_no_follow", publish_then_lose_process
        )
        _apply(client, operation)
        assert published.wait(30), "worker never reached publication"
    monkeypatch.setattr(solarr.library.file_organization, "_unlink_no_follow", refuse_unlink)

    with host.start() as restarted:
        recovered = _operation(restarted, operation["id"])

    assert recovered["entries"][0]["status"] == "failed"
    [entry] = _journal(host, operation["id"]).get(operation["id"]).entries
    assert entry.phase == "recorded"

    # A row an earlier recovery wrote back to publishing (in an earlier version), its
    # records already at the destination: a retry still completes it.
    with create_library_engine(host.database).begin() as connection:
        connection.execute(update(FileOrganizationEntryRow).values(phase="publishing"))
    monkeypatch.setattr(solarr.library.file_organization, "_unlink_no_follow", original_unlink)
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
    original_publish = solarr.library.file_organization._link_no_follow

    def paused_publish(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.library.file_organization.FileIdentity,
    ) -> None:
        entered.set()
        assert release.wait(30), "test did not release publication"
        original_publish(source, destination, target_root, identity)

    with host.start() as client:
        host.seed(client)
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        monkeypatch.setattr(solarr.library.file_organization, "_link_no_follow", paused_publish)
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
    original_publish = solarr.library.file_organization._link_no_follow
    original_stage = solarr.imports.manual._stage

    def paused_publish(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.library.file_organization.FileIdentity,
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
        monkeypatch.setattr(solarr.library.file_organization, "_link_no_follow", paused_publish)
        monkeypatch.setattr(solarr.imports.manual, "_stage", observed_stage)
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


def _query(database: Path, sql: str) -> list[tuple[Any, ...]]:
    with sqlite3.connect(database) as connection:
        return connection.execute(sql).fetchall()


def _unfinished(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch, phase: str
) -> tuple[dict[str, Any], tuple[ItemFile, ...]]:
    """An operation whose one entry failed while in ``phase``."""

    original_publish = solarr.library.file_organization._link_no_follow

    def publish_then_fail(
        source: Path,
        destination: Path,
        target_root: Path,
        identity: solarr.library.file_organization.FileIdentity,
    ) -> None:
        original_publish(source, destination, target_root, identity)
        raise OSError(errno.EIO, "simulated publication failure")

    def fail_unlink(path: Path, identity: solarr.library.file_organization.FileIdentity) -> None:
        raise OSError(errno.EIO, "simulated cleanup failure")

    with host.start() as client:
        original = host.seed(client)
        operation = _preview(client)
        if phase == "publishing":
            monkeypatch.setattr(
                solarr.library.file_organization, "_link_no_follow", publish_then_fail
            )
        else:
            monkeypatch.setattr(solarr.library.file_organization, "_unlink_no_follow", fail_unlink)
        _apply(client, operation)
        finished = _terminal(client, operation["id"])
    monkeypatch.undo()
    assert finished["state"] == "partial", finished
    assert _query(host.database, "SELECT phase FROM file_organization_entries") == [(phase,)]
    return operation, original


@pytest.mark.parametrize("phase", ["publishing", "recorded"])
@pytest.mark.parametrize("state", ["partial", "interrupted"])
def test_migration_0061_refuses_active_org_op_before_ddl_and_allows_retrying_interrupted_and_partial(
    host: SafetyHost,
    monkeypatch: pytest.MonkeyPatch,
    real_migrations: None,
    state: str,
    phase: str,
) -> None:
    del real_migrations
    operation, original = _unfinished(host, monkeypatch, phase)
    destination = Path(operation["entries"][0]["destination"])
    downgrade_to(host.database, "0060_quality_domains_and_format_scope")

    for active in ("queued", "running"):
        _query(host.database, f"UPDATE file_organization_operations SET state = '{active}'")
        with pytest.raises(RuntimeError, match="start the previous version once to finish"):
            migrate(host.database)
        assert _query(host.database, "SELECT version_num FROM alembic_version") == [
            ("0060_quality_domains_and_format_scope",)
        ]
        assert not _query(
            host.database, "SELECT name FROM sqlite_master WHERE name = 'item_file_parts'"
        )

    _query(host.database, f"UPDATE file_organization_operations SET state = '{state}'")
    migrate(host.database)

    with host.start() as upgraded:
        assert _operation(upgraded, operation["id"])["state"] == state
        retried = upgraded.post(
            f"/api/v1/file-organization/{operation['id']}/retry", headers=HEADERS
        )
        assert retried.status_code == 202, retried.text
        completed = _terminal(upgraded, operation["id"])

    assert completed["state"] == "completed", completed
    assert not host.source.exists()
    assert destination.read_bytes() == b"managed episode pack"
    _assert_grouped_records(host, destination, original)
    assert _query(host.database, "SELECT DISTINCT path FROM item_file_parts") == [
        (str(destination),)
    ]


class _HugeInodeOs:
    """``os`` on a mount that numbers its files from 2**63, as mergerfs can."""

    def __getattr__(self, name: str) -> Any:
        return getattr(os, name)

    @staticmethod
    def _renumbered(found: os.stat_result) -> SimpleNamespace:
        names = ("st_mode", "st_dev", "st_size", "st_mtime_ns")
        return SimpleNamespace(
            st_ino=found.st_ino + 2**63, **{name: getattr(found, name) for name in names}
        )

    def stat(self, *args: Any, **kwargs: Any) -> SimpleNamespace:
        return self._renumbered(os.stat(*args, **kwargs))

    def fstat(self, descriptor: int) -> SimpleNamespace:
        return self._renumbered(os.fstat(descriptor))


@pytest.fixture
def huge_inodes() -> Iterator[None]:
    # No filesystem at hand gives such numbers, so the syscalls answer them. Its
    # own patcher, because ``_unfinished`` undoes the test's.
    with pytest.MonkeyPatch.context() as mount:
        mount.setattr(solarr.library.file_organization, "os", _HugeInodeOs())
        yield


def _retry(client: TestClient, operation: dict[str, Any]) -> dict[str, Any]:
    response = client.post(f"/api/v1/file-organization/{operation['id']}/retry", headers=HEADERS)
    assert response.status_code == 202, response.text
    return _terminal(client, operation["id"])


def _stored_inodes(host: SafetyHost) -> list[tuple[Any, ...]]:
    return _query(
        host.database, "SELECT typeof(source_inode), source_inode FROM file_organization_entries"
    )


def test_a_file_with_a_huge_inode_is_previewed_and_organized(
    host: SafetyHost, huge_inodes: None
) -> None:
    with host.start() as client:
        original = host.seed(client)
        inode = host.source.stat().st_ino + 2**63
        operation = _preview(client)
        assert _stored_inodes(host) == [("text", str(inode))]
        _apply(client, operation)
        finished = _terminal(client, operation["id"])

    assert finished["state"] == "completed", finished
    destination = Path(operation["entries"][0]["destination"])
    assert not host.source.exists()
    assert destination.read_bytes() == b"managed episode pack"
    _assert_grouped_records(host, destination, original)


@pytest.mark.parametrize("phase", ["publishing", "recorded"])
@pytest.mark.parametrize("resume", ["retry", "startup"])
def test_an_unfinished_move_of_a_file_with_a_huge_inode_is_finished(
    host: SafetyHost,
    monkeypatch: pytest.MonkeyPatch,
    huge_inodes: None,
    phase: str,
    resume: str,
) -> None:
    operation, original = _unfinished(host, monkeypatch, phase)
    if resume == "startup":
        _query(host.database, "UPDATE file_organization_operations SET state = 'running'")
    with host.start() as client:
        finished = (
            _retry(client, operation) if resume == "retry" else _terminal(client, operation["id"])
        )

    assert finished["state"] == "completed", finished
    destination = Path(operation["entries"][0]["destination"])
    assert not host.source.exists()
    _assert_grouped_records(host, destination, original)


@pytest.mark.parametrize("phase", ["publishing", "recorded"])
def test_migration_0065_keeps_an_unfinished_move_retryable(
    host: SafetyHost, monkeypatch: pytest.MonkeyPatch, real_migrations: None, phase: str
) -> None:
    del real_migrations
    operation, original = _unfinished(host, monkeypatch, phase)
    inode = Path(operation["entries"][0]["destination"]).stat().st_ino
    downgrade_to(host.database, "0064_manual_import_journal")
    assert _stored_inodes(host) == [("integer", inode)]
    # What an upgrade stopped halfway leaves behind.
    _query(host.database, "CREATE TABLE _alembic_tmp_file_organization_entries (id VARCHAR)")

    migrate(host.database)

    assert _stored_inodes(host) == [("text", str(inode))]
    with host.start() as upgraded:
        finished = _retry(upgraded, operation)
    assert finished["state"] == "completed", finished
    assert not host.source.exists()
    _assert_grouped_records(host, Path(operation["entries"][0]["destination"]), original)


@pytest.mark.parametrize("phase", ["publishing", "recorded"])
@pytest.mark.parametrize("state", ["queued", "running"])
def test_downgrade_0065_refuses_only_an_active_operation_with_a_huge_inode(
    host: SafetyHost,
    monkeypatch: pytest.MonkeyPatch,
    real_migrations: None,
    huge_inodes: None,
    phase: str,
    state: str,
) -> None:
    del real_migrations
    _unfinished(host, monkeypatch, phase)
    before = _stored_inodes(host)
    _query(host.database, f"UPDATE file_organization_operations SET state = '{state}'")
    with pytest.raises(RuntimeError, match="start this version once to finish"):
        downgrade_to(host.database, "0064_manual_import_journal")
    assert _stored_inodes(host) == before

    # Resting again, as startup leaves one it cannot finish.
    _query(host.database, "UPDATE file_organization_operations SET state = 'interrupted'")
    downgrade_to(host.database, "0064_manual_import_journal")
    assert _stored_inodes(host) == [("null", None)]


def test_downgrade_0065_forgets_a_huge_inode_no_move_has_used(
    host: SafetyHost, real_migrations: None
) -> None:
    del real_migrations
    with host.start() as client:
        host.seed(client)
        operation = _preview(client)
    largest = 2**63 - 1
    for inode, stored in (
        (largest, ("integer", largest)),
        (largest + 1, ("null", None)),
        (2**64 - 1, ("null", None)),
    ):
        _query(host.database, f"UPDATE file_organization_entries SET source_inode = '{inode}'")
        downgrade_to(host.database, "0064_manual_import_journal")
        assert _stored_inodes(host) == [stored]
        migrate(host.database)

    with host.start() as client:
        _apply(client, operation)
        finished = _terminal(client, operation["id"])
    assert finished["entries"][0]["status"] == "failed"
    assert host.source.exists()


# With the first-part holder, one header's path moves; without it no header does,
# so only the parts can say whether a move has landed.
@pytest.mark.parametrize("first_part_holder", [True, False])
def test_file_organization_commit_repath_updates_header_and_part_path_atomically(
    tmp_path: Path, first_part_holder: bool
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        files = ItemFileStore(engine)
        store = FileOrganizationStore(engine)
        old, new, other = "/tv/show/old.mkv", "/tv/show/new.mkv", "/tv/show/first.mkv"
        # One episode's only file, and the second of another episode's two.
        for item, parts in (
            ("s01e01", (ItemFilePart(old, size=3),)),
            ("s01e02", (ItemFilePart(other, size=1), ItemFilePart(old, size=3, position=1))),
        ):
            path, size = header_of(parts)
            files.record(ItemFile(None, TARGET, item, path, "unknown", size=size, parts=parts))
        if not first_part_holder:
            files.forget(TARGET, "s01e01")
        records = files.list(TARGET)
        items = tuple(record.item_key for record in records)
        entry = OrganizationEntry(
            "entry",
            items,
            items,
            old,
            new,
            "ready",
            "",
            tuple(record.id for record in records if record.id is not None),
            tuple(solarr.library.file_organization._record_snapshot(record) for record in records),
        )
        operation = store.create(TARGET, ManagedLocation("/tv/show", "/tv", "/tv"), (entry,)).id
        store.mark_publishing(operation, "entry")

        def paths() -> list[tuple[str, int | None, tuple[str, ...]]]:
            return [(file.path, file.size, file.all_paths) for file in files.list(TARGET)]

        moved: list[tuple[str, int | None, tuple[str, ...]]] = (
            [(new, 3, (new,))] if first_part_holder else []
        )
        moved.append((other, 4, (other, new)))
        before = paths()
        refuse_writes(database, "item_file_parts", "database write failed")
        with pytest.raises(DatabaseError, match="database write failed"):
            store.commit_repath(operation, "entry")
        assert paths() == before
        assert store.get(operation).entries[0].phase == "publishing"
        allow_writes(database, "item_file_parts")

        # Repeated, as recovery repeats a commit that landed.
        for _ in range(2):
            store.validate_entry(operation, "entry")
            store.commit_repath(operation, "entry")
            assert paths() == moved
        assert store.get(operation).entries[0].phase == "recorded"
        assert store.paths_at(new) == (TARGET,)
        assert store.paths_at(old) == ()
    finally:
        engine.dispose()
