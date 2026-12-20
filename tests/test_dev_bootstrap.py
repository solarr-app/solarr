"""Focused contracts for persistent lab bootstrap and upgrade cleanup."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from docker.dev import verify


def test_upgrade_failure_after_import_restores_profile_and_web_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before_path = tmp_path / "before.mkv"
    upgraded_path = tmp_path / "upgraded.mkv"
    before_path.write_bytes(b"web")
    upgraded_path.write_bytes(b"bluray")
    before_stat = before_path.stat()
    before_entry: dict[str, Any] = {"path": str(before_path), "quality": "webdl-1080p"}
    upgraded_entry: dict[str, Any] = {
        "path": str(upgraded_path),
        "quality": "bluray-1080p",
    }
    restored_entry = dict(before_entry)
    before_proof: dict[str, Any] = {
        "device": before_stat.st_dev,
        "inode": before_stat.st_ino,
        "sha256": "same-fixture-payload",
        "hardlink_source": str(before_path),
        "quality": "webdl-1080p",
    }
    profile: dict[str, Any] = {
        "key": verify.SERIES_PROFILE,
        "name": "Web",
        "groups": [["webdl-1080p"]],
        "language": None,
        "format_scores": {},
        "min_format_score": 0,
        "cutoff": "webdl-1080p",
        "cutoff_format_score": 0,
        "upgrade_allowed": True,
        "min_upgrade_format_score": 1,
    }
    writes: list[dict[str, Any]] = []

    class FakeSolarr:
        def request(self, method: str, path: str, body: object | None = None) -> Any:
            if method == "GET":
                return profile
            assert method == "PUT" and isinstance(body, dict)
            typed = cast(dict[str, Any], body)
            writes.append(typed)
            return typed

    records: Iterator[dict[str, Any]] = iter(
        (
            {
                "id": "upgrade",
                "state": "grabbed",
                "release": {"protocol": "torrent"},
                "download_client": "lab-qbt",
            },
            {"id": "restore", "state": "grabbed"},
        )
    )
    item_files: Iterator[dict[str, Any]] = iter(
        (before_entry, upgraded_entry, upgraded_entry, restored_entry, restored_entry)
    )
    proofs: list[object] = [
        before_proof,
        verify.LabFailure("post-import proof failed"),
        before_proof,
    ]
    imported: list[str] = []

    def start(_target: str, _item: str) -> dict[str, Any]:
        return next(records)

    def item_file(_target: str, _item: str) -> dict[str, Any]:
        return next(item_files)

    monkeypatch.setattr(verify, "SOLARR", FakeSolarr())
    monkeypatch.setattr(verify, "RESTORE_JOURNAL", tmp_path / "upgrade-journal.json")
    monkeypatch.setattr(verify, "_start", start)
    monkeypatch.setattr(verify, "_item_file", item_file)

    def wait_import(record: dict[str, Any], _target: str, _item: str) -> dict[str, Any]:
        imported.append(str(record["id"]))
        return {**record, "state": "imported"}

    def verify_file(_entry: dict[str, Any]) -> dict[str, Any]:
        result = proofs.pop(0)
        if isinstance(result, Exception):
            raise result
        assert isinstance(result, dict)
        return cast(dict[str, Any], result)

    monkeypatch.setattr(verify, "_wait_import", wait_import)
    monkeypatch.setattr(verify, "_verify_file", verify_file)

    with pytest.raises(verify.LabFailure, match="post-import proof failed"):
        verify.verify_upgrade("tv/show", "s01e02")

    assert len(writes) == 2
    assert writes[0]["cutoff"] == "bluray-1080p"
    assert writes[1] == profile
    assert imported == ["upgrade", "restore"]
    assert not verify.RESTORE_JOURNAL.exists()


def test_repeat_acquisition_still_checks_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    def item_file(_target: str, _item: str) -> dict[str, Any]:
        return {"path": "/library/file"}

    def acquisition(_target: str, _item: str) -> dict[str, Any]:
        return {
            "state": "imported",
            "release": {"protocol": "usenet"},
            "download_client": "lab-sab",
        }

    monkeypatch.setattr(verify, "_item_file", item_file)
    monkeypatch.setattr(verify, "_existing_acquisition", acquisition)

    with pytest.raises(verify.LabFailure, match="used usenet"):
        verify._acquire("movie/example", "default", "torrent", "lab-qbt")


def test_interrupted_recovery_keeps_journal_when_inode_mismatches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    journal = tmp_path / "upgrade-journal.json"
    journal.write_text(
        """{"target":"tv/show","item":"s01e02","profile":{"key":"lab-series-web"},"inode":[1,2],"quality":"webdl-1080p","sha256":"expected"}"""
    )

    class FakeSolarr:
        def request(self, _method: str, _path: str, _body: object | None = None) -> dict[str, Any]:
            return {}

    monkeypatch.setattr(verify, "RESTORE_JOURNAL", journal)
    monkeypatch.setattr(verify, "SOLARR", FakeSolarr())

    def item_file(_target: str, _item: str) -> dict[str, Any]:
        return {"path": str(tmp_path / "restored.mkv"), "quality": "webdl-1080p"}

    def inode(_entry: dict[str, Any] | None) -> tuple[int, int]:
        return 1, 2

    def proof(_entry: dict[str, Any]) -> dict[str, Any]:
        return {"device": 9, "inode": 9, "sha256": "expected"}

    monkeypatch.setattr(verify, "_item_file", item_file)
    monkeypatch.setattr(verify, "_entry_inode", inode)
    monkeypatch.setattr(verify, "_verify_file", proof)

    with pytest.raises(verify.LabFailure, match="wrong hardlink"):
        verify.recover_interrupted_upgrade()

    assert journal.is_file()


def test_restore_hardlink_preserves_preexisting_temporary_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloads = tmp_path / "downloads"
    library = tmp_path / "library"
    downloads.mkdir()
    library.mkdir()
    source = downloads / "source.mkv"
    source.write_bytes(b"web")
    destination = library / "episode.mkv"
    destination.write_bytes(b"bluray")
    sentinel = library / ".episode.mkv.lab-restore"
    sentinel.write_bytes(b"operator data")
    source_stat = source.stat()

    monkeypatch.setattr(verify, "DOWNLOAD_ROOT", downloads)

    verify._restore_hardlink({"path": str(destination)}, (source_stat.st_dev, source_stat.st_ino))

    assert destination.samefile(source)
    assert sentinel.read_bytes() == b"operator data"
    assert list(library.glob(".episode.mkv.lab-restore-*")) == []
