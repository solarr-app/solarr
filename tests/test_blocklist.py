"""A durable release blocklist and deliberate recovery (ADR-0046).

The identity rules are pure and tested directly. Everything else is driven
through the native and compatibility HTTP surfaces over one real host, because
the acceptance is about what a person or a compatibility client observes: a
blocked release is not chosen again by search, retry or a restarted host, the
manual search says why, unblocking restores it, and removal and deletion only
happen when asked.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Generator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from threading import Event
from time import sleep
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from solarr.acquisition.blocklist import (
    BLOCK_NOT_SAVED,
    CLIENT_KEPT_TRANSFER,
    LIVE_TRANSFER,
    REMOVAL_NOT_SAVED_CLIENT_TOLD,
    REMOVAL_NOT_SAVED_DATA_DELETED,
    SEARCH_NOT_SAVED,
    BlocklistEntry,
    ReleaseIdentity,
    info_hash,
    matching_entry,
    same_release,
)
from solarr.api.app import create_app
from solarr.compat import library_reads
from solarr.media import LibraryTarget
from solarr.plugins.channel import ScriptedCall, ScriptedPluginChannel
from solarr.plugins.registry import ActivationError
from solarr.queue import AcquisitionState
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus, IndexerQuery, Release

from .conftest import allow_writes, calls_of, pipeline_plugins, refuse_writes

HEADERS = {"X-Api-Key": "api-secret"}
PROFILE: dict[str, Any] = {"key": "hd", "name": "HD", "groups": [["bluray-1080p"]]}
HEX = "c12fe1c06bba254a9dc9f519b335aa7c1367a88a"


# -- identity -----------------------------------------------------------------


def test_magnet_info_hashes_normalize_and_anything_else_has_none() -> None:
    assert info_hash(f"magnet:?xt=urn:btih:{HEX.upper()}&dn=x") == HEX
    base32 = "YEX6DQDLXISUVHOJ6UM3GNNKPQJWPKEK"
    assert info_hash(f"magnet:?xt=urn:btih:{base32}") == HEX
    assert info_hash("http://indexer.invalid/t/1.torrent?apikey=secret") is None
    assert info_hash("magnet:?xt=urn:btih:not-a-hash") is None


def _identity(**overrides: Any) -> ReleaseIdentity:
    values: dict[str, Any] = {
        "title": "Show.S01E02.1080p.BluRay.x264-GRP",
        "protocol": "torrent",
        "indexer": "alpha",
        "size": 555,
        "info_hash": None,
    }
    return ReleaseIdentity(**(values | overrides))


def test_a_hash_match_wins_and_different_hashes_never_match() -> None:
    blocked = _identity(info_hash=HEX)
    assert same_release(blocked, _identity(title="Renamed", indexer="beta", info_hash=HEX))
    assert not same_release(blocked, _identity(info_hash="0" * 40))


def test_titles_match_by_indexer_or_by_size_across_indexers() -> None:
    blocked = _identity()
    assert same_release(blocked, _identity(title=" show.s01e02.1080p.bluray.x264-grp ", size=1))
    # The same release answered by a second indexer is recognised by its size.
    assert same_release(blocked, _identity(indexer="beta"))
    # A same-named release of another size from another indexer is not it.
    assert not same_release(blocked, _identity(indexer="beta", size=777))
    assert not same_release(blocked, _identity(indexer="beta", size=None))
    assert not same_release(blocked, _identity(protocol="usenet"))
    assert not same_release(blocked, _identity(title="Show.S01E03.1080p.BluRay.x264-GRP"))


def test_an_entry_with_no_indexer_and_no_size_blocks_the_exact_title() -> None:
    blocked = _identity(indexer=None, size=None)
    assert same_release(blocked, _identity(indexer="beta", size=999))
    assert not same_release(blocked, _identity(title="Other"))


def test_matching_ignores_items_so_a_pack_entry_blocks_an_episode_search() -> None:
    target = LibraryTarget("tv", "show")
    pack = BlocklistEntry(
        "7",
        target,
        ("s01e01", "s01e02"),
        _identity(),
        "fake",
        datetime.now(UTC),
    )
    release = Release(
        "Show.S01E02.1080p.BluRay.x264-GRP", "http://x.invalid", 555, protocol="torrent"
    )
    assert matching_entry((pack,), release, "alpha") == pack


# -- host ---------------------------------------------------------------------


@contextmanager
def _host(tmp_path: Path, *, configure: bool = True) -> Generator[TestClient]:
    """One host over ``tmp_path``; ``configure=False`` restarts over the same data."""

    library = tmp_path / "library"
    library.mkdir(exist_ok=True)
    app = create_app(
        tmp_path / "library.db", "api-secret", library_root=library, plugins=pipeline_plugins()
    )
    with TestClient(app) as started:
        if configure:
            writes: list[tuple[str, dict[str, Any]]] = [
                ("/api/v1/quality-profiles", PROFILE),
                ("/api/v1/root-folders", {"path": str(library)}),
                (
                    "/api/v1/metadata-providers",
                    {
                        "key": "controlled",
                        "name": "Controlled",
                        "plugin_id": "test.controlled-metadata",
                        "configuration": {},
                    },
                ),
                (
                    "/api/v1/indexers",
                    {
                        "key": "indexer",
                        "name": "Controlled indexer",
                        "plugin_id": "example.pipeline.indexer",
                        "configuration": {
                            "endpoint": "http://controlled.invalid",
                            "protocol": "torrent",
                        },
                    },
                ),
                (
                    "/api/v1/download-clients",
                    {
                        "key": "client",
                        "name": "Client",
                        "plugin_id": "example.pipeline.client",
                        "configuration": {"directory": str(tmp_path / "downloads")},
                    },
                ),
            ]
            for path, body in writes:
                response = started.post(path, headers=HEADERS, json=body)
                assert response.status_code in {200, 201}, response.text
        yield started


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with _host(tmp_path) as started:
        yield started


def _add(
    client: TestClient, kind: str, namespace: str, identifier: str, **options: object
) -> tuple[str, list[str]]:
    added = client.post(
        "/api/v1/library",
        headers=HEADERS,
        json={
            "kind": kind,
            "namespace": namespace,
            "id": identifier,
            "profile": "hd",
            **options,
            "root_folder": client.get("/api/v1/root-folders", headers=HEADERS).json()[0]["path"],
        },
    )
    assert added.status_code == 201, added.text
    target = added.json()["target"]
    detail = client.get(f"/api/v1/library/{target}", headers=HEADERS).json()
    return target, [row["key"] for row in detail["items"]]


def _search(client: TestClient, target: str, items: list[str]) -> dict[str, Any]:
    started = client.post(
        "/api/v1/acquisitions", headers=HEADERS, json={"target": target, "items": items}
    )
    assert started.status_code == 201, started.text
    return started.json()


def _block(client: TestClient, *acquisitions: str, **options: Any) -> dict[str, Any]:
    response = client.post(
        "/api/v1/blocklist",
        headers=HEADERS,
        json={"acquisitions": list(acquisitions), **options},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _entries(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/v1/blocklist", headers=HEADERS, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _settled(client: TestClient, operation_id: str) -> dict[str, Any]:
    current: dict[str, Any] = {}
    for _ in range(100):
        current = client.get(f"/api/v1/search-operations/{operation_id}", headers=HEADERS).json()
        if current["state"] in {"completed", "failed", "cancelled"}:
            break
        sleep(0.02)
    return current


def _scripts(client: TestClient) -> dict[tuple[str, str], Callable[[ScriptedCall], object]]:
    return cast(ScriptedPluginChannel, _runtime(client).download_clients.channel).scripts


def _client_removals(client: TestClient) -> list[bool]:
    """Each removal the download client receives, as its ``delete_data``.

    The default-removal test below proves this list does see a removal.
    """

    removals: list[bool] = []

    def record(call: ScriptedCall) -> None:
        removals.append(cast(bool, call.keywords["delete_data"]))

    _scripts(client)[("*", "remove")] = record
    return removals


def _runtime(client: TestClient) -> Any:
    return cast(Any, client.app).state.runtime


def test_block_only_records_identity_and_never_touches_the_client_or_disk(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    payload = next((tmp_path / "downloads").glob("*.mkv"))

    removals = _client_removals(client)

    answer = _block(client, grabbed["id"], reason="fake release")

    assert removals == []
    assert answer["blocked"] == 1 and answer["failed"] == 0
    outcome = answer["outcomes"][0]
    assert outcome["created"] is True
    assert (outcome["removed"], outcome["deleted_data"], outcome["search_operation"]) == (
        False,
        False,
        None,
    )
    entry = outcome["entry"]
    assert entry["release_title"] == grabbed["release"]["title"]
    assert entry["reason"] == "fake release"
    assert entry["indexer"] == "indexer"
    assert entry["indexer_name"] == "Controlled indexer"
    assert entry["size"] == grabbed["release"]["size"]
    assert entry["acquisition"] == grabbed["id"]
    assert entry["title"] and entry["created"]
    # The indexer's URLs carry credentials and are never part of an entry.
    assert "download_url" not in entry and "info_url" not in entry
    assert payload.is_file()
    queue = client.get("/api/v1/queue", headers=HEADERS).json()["items"]
    assert [row["id"] for row in queue] == [grabbed["id"]]
    listed = _entries(client)
    assert listed["total"] == 1 and listed["items"][0]["id"] == entry["id"]


def test_search_retry_and_restart_exclude_a_blocked_release_and_unblock_restores_it(
    tmp_path: Path,
) -> None:
    with _host(tmp_path) as client:
        target, items = _add(client, "movie", "tmdb", "78")
        grabbed = _search(client, target, items)
        entry = _block(client, grabbed["id"], remove=True)["outcomes"][0]["entry"]

        again = _search(client, target, items)
        assert again["state"] == "failed"
        blocked_reason = (
            f"release is blocklisted since {entry['created'][:10]}: Manually blocklisted"
        )
        assert {row["reason"]: row["category"] for row in again["rejections"]}[
            blocked_reason
        ] == "blocklisted"

        retried = client.post(f"/api/v1/acquisitions/{again['id']}/retry", headers=HEADERS)
        assert retried.status_code == 201, retried.text
        assert retried.json()["state"] == "failed"

    with _host(tmp_path, configure=False) as restarted:
        after_restart = _search(restarted, target, items)
        assert after_restart["state"] == "failed"
        # The manual search explains the exclusion and still lets a person
        # overrule it, as the profile's refusals can be.
        listed = restarted.get(
            "/api/v1/releases", headers=HEADERS, params={"target": target, "items": items}
        ).json()
        blocked = next(row for row in listed if row["blocklist_id"] is not None)
        assert (blocked["accepted"], blocked["grabbable"], blocked["blocklist_id"]) == (
            False,
            True,
            entry["id"],
        )
        assert blocked["reason"] == blocked_reason

        removed = restarted.delete(f"/api/v1/blocklist/{entry['id']}", headers=HEADERS)
        assert removed.status_code == 200 and removed.json()["id"] == entry["id"]
        assert (
            restarted.delete(f"/api/v1/blocklist/{entry['id']}", headers=HEADERS).status_code == 404
        )
        assert _search(restarted, target, items)["state"] == "grabbed"


def test_a_completed_release_without_video_is_blocklisted_and_never_regrabbed(
    client: TestClient, tmp_path: Path
) -> None:
    """A fake release (no video, an executable) was regrabbed hourly."""

    target, items = _add(client, "movie", "tmdb", "78", minimum_availability="announced")
    grabbed = _search(client, target, items)
    acquisitions = _runtime(client).acquisitions
    record = acquisitions.get(grabbed["id"])
    downloads = tmp_path / "downloads"
    payload = next(downloads.glob("*.mkv"))
    executable = payload.with_suffix(".exe")
    payload.rename(executable)
    (downloads / f"{record.handle}.transfer").write_text(str(executable))

    failed = _runtime(client).imports.import_completed(grabbed["id"])

    assert failed.state == "failed"
    assert failed.message == "completed transfer contains no video file; release blocklisted"
    # The transfer and its data stay for a person to inspect (ADR-0040).
    assert executable.is_file()
    entries = _entries(client)["items"]
    assert [(e["release_title"], e["acquisition"]) for e in entries] == [
        (grabbed["release"]["title"], grabbed["id"])
    ]
    assert entries[0]["reason"] == "Import failed: completed transfer contains no video file"

    operations = _operations(client, target)
    assert len(operations) == 2
    replacement = _settled(client, operations[0]["id"])
    again = client.get(f"/api/v1/acquisitions/{replacement['acquisition']}", headers=HEADERS).json()
    assert again["state"] == "failed"
    blocked_reason = (
        f"release is blocklisted since {entries[0]['created'][:10]}: "
        "Import failed: completed transfer contains no video file"
    )
    assert blocked_reason in {row["reason"] for row in again["rejections"]}
    assert _entries(client)["total"] == 1


def _operations(client: TestClient, target: str) -> list[dict[str, Any]]:
    response = client.get("/api/v1/search-operations", headers=HEADERS, params={"target": target})
    return response.json()


def _unimportable(client: TestClient, tmp_path: Path) -> None:
    executable = tmp_path / "fake.exe"
    executable.touch()
    _scripts(client)[("*", "status")] = lambda call: DownloadStatus(
        cast(DownloadHandle, call.arguments[0]), DownloadState.COMPLETED, files=(str(executable),)
    )


def test_replacement_search_grabs_different_releases_until_the_target_limit(
    client: TestClient, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    target, items = _add(client, "movie", "tmdb", "78", minimum_availability="announced")

    def search(call: ScriptedCall) -> tuple[Release, ...]:
        query = cast(IndexerQuery, call.arguments[0]).query.replace(" ", ".")
        return tuple(
            Release(
                f"{query}.1080p.BluRay.x264-GRP{number}",
                f"http://controlled.invalid/{number}.torrent",
                size=555,
                seeders=number,
                protocol="torrent",
            )
            for number in range(1, 5)
        )

    _scripts(client)[("*", "search")] = search
    _unimportable(client, tmp_path)
    grabbed = _search(client, target, items)
    seen = {grabbed["release"]["title"]}
    identifier = grabbed["id"]
    for expected in (2, 3):
        assert _runtime(client).imports.import_completed(identifier).state == "failed"
        operations = _operations(client, target)
        assert len(operations) == expected
        settled = _settled(client, operations[0]["id"])
        identifier = settled["acquisition"]
        acquired = _runtime(client).acquisitions.get(identifier)
        assert acquired.state == AcquisitionState.GRABBED
        assert acquired.release.title not in seen
        seen.add(acquired.release.title)

    assert _runtime(client).imports.import_completed(identifier).state == "failed"
    assert len(_operations(client, target)) == 3
    assert _entries(client)["total"] == 3
    assert "limit of 2 import failures in 24 hours" in caplog.text

    # Once the failure entries age out, a later automatic grab gets a fresh budget.
    with closing(sqlite3.connect(tmp_path / "library.db")) as db, db:
        db.execute("UPDATE release_blocklist SET created = '2020-01-01 00:00:00'")
    fourth = _search(client, target, items)
    assert fourth["state"] == "grabbed" and fourth["release"]["title"] not in seen
    assert _runtime(client).imports.import_completed(fourth["id"]).state == "failed"
    assert len(_operations(client, target)) == 5


def test_unmonitoring_during_a_replacement_search_prevents_dispatch(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78", minimum_availability="announced")
    grabbed = _search(client, target, items)
    _unimportable(client, tmp_path)
    searching, resume = Event(), Event()

    def search(call: ScriptedCall) -> tuple[Release, ...]:
        searching.set()
        assert resume.wait(5)
        query = cast(IndexerQuery, call.arguments[0]).query.replace(" ", ".")
        return (
            Release(
                f"{query}.1080p.BluRay.x264-REPLACEMENT",
                "http://controlled.invalid/replacement.torrent",
                size=555,
                seeders=5,
                protocol="torrent",
            ),
        )

    _scripts(client)[("*", "search")] = search
    assert _runtime(client).imports.import_completed(grabbed["id"]).state == "failed"
    try:
        assert searching.wait(5)
        edited = client.put(
            f"/api/v1/library/{target}/monitoring", headers=HEADERS, json={"monitored": False}
        )
        assert edited.status_code == 200, edited.text
    finally:
        resume.set()

    replacement = _settled(client, _operations(client, target)[0]["id"])
    assert replacement["state"] == "failed"
    assert "no longer monitored" in replacement["message"]
    assert _runtime(client).acquisitions.live() == ()


@pytest.mark.parametrize("kind", ["manual", "unmonitored_title", "unmonitored_item"])
def test_failed_grab_blocks_without_replacing_manual_or_unmonitored_items(
    client: TestClient, tmp_path: Path, kind: str
) -> None:
    if kind == "unmonitored_item":
        target, episodes = _add(client, "series", "tvdb", "81189")
        items = [episodes[1]]
    else:
        target, items = _add(client, "movie", "tmdb", "78", minimum_availability="announced")
    if kind == "manual":
        listed = client.get(
            "/api/v1/releases", headers=HEADERS, params={"target": target, "items": items}
        ).json()
        candidate = next(row for row in listed if row["accepted"])
        grabbed = client.post(
            "/api/v1/releases/grab", headers=HEADERS, json={"candidate": candidate["id"]}
        ).json()
    else:
        grabbed = _search(client, target, items)
        flags = {"items": {items[0]: False}} if kind == "unmonitored_item" else {"monitored": False}
        edited = client.put(f"/api/v1/library/{target}/monitoring", headers=HEADERS, json=flags)
        assert edited.status_code == 200, edited.text
    before = _operations(client, target)
    _unimportable(client, tmp_path)

    assert _runtime(client).imports.import_completed(grabbed["id"]).state == "failed"
    assert _entries(client)["total"] == 1
    assert _operations(client, target) == before


def test_a_video_the_host_cannot_see_names_the_folder_and_imports_once_it_can(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A path the host cannot read is a host problem, not a bad release.

    It is retried without another download, as upstream's pending import is.
    """

    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    video = tmp_path / "client" / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"
    _complete_with(client, monkeypatch, [video])

    def attempt() -> dict[str, Any]:
        answer = client.post(f"/api/v1/acquisitions/{grabbed['id']}/import", headers=HEADERS)
        assert answer.status_code == 200, answer.text
        return cast(dict[str, Any], answer.json())

    missing = attempt()
    reason = (
        f"{video.parent} does not exist on this host; the download client saved it there, "
        "and both must see the folder under the same path"
    )
    assert (missing["state"], missing["message"]) == (
        "grabbed",
        f"not imported yet, retrying: {reason}",
    )
    assert missing["import_failures"] == [{"file": video.name, "reason": reason, "unseen": True}]

    video.parent.mkdir()
    empty = attempt()
    assert empty["state"] == "grabbed"
    assert f"the folder {video.parent} does not hold {video.name} for this host" in empty["message"]
    assert _entries(client)["total"] == 0

    video.write_bytes(b"a video")
    imported = attempt()
    assert (imported["state"], imported["import_failures"]) == ("imported", [])


def _complete_with(client: TestClient, monkeypatch: pytest.MonkeyPatch, files: list[Path]) -> None:
    """The client reports the transfer finished with exactly these files."""

    def status(_client: str, handle: DownloadHandle, **_kwargs: object) -> DownloadStatus:
        return DownloadStatus(
            handle, DownloadState.COMPLETED, "complete", tuple(str(path) for path in files)
        )

    for method in ("status", "inspect"):
        _scripts(client)[("*", method)] = lambda call: status(
            call.generation.instance, cast(DownloadHandle, call.arguments[0])
        )


def _grab_and_complete(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    names: dict[str, int],
    *,
    folder: str = "Blade.Runner.1982.1080p.BluRay.x264-GRP",
    series: bool = False,
) -> tuple[Any, list[Path]]:
    """Grab the movie (or one episode), then finish its transfer as ``names``.

    ``names`` maps a path under ``downloads/<folder>`` to its size (-1 = absent);
    files are sparse, so a realistic episode size costs no disk.
    """

    if series:
        target, items = _add(client, "series", "tvdb", "81189")
        items = items[:1]
    else:
        target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    files: list[Path] = []
    for name, size in names.items():
        path = tmp_path / "downloads" / folder / name
        if size >= 0:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("wb") as handle:
                handle.truncate(size)
        files.append(path)
    _complete_with(client, monkeypatch, files)
    return _runtime(client).imports.import_completed(grabbed["id"]), files


@pytest.mark.parametrize("suffix", [".m2ts", ".wmv", ".mpg", ".mov", ".vob", ".iso"])
def test_upstream_video_containers_import_rather_than_being_blocked(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, suffix: str
) -> None:
    imported, _files = _grab_and_complete(
        client, monkeypatch, tmp_path, {f"Blade.Runner.1982{suffix}": 2048, "info.nfo": 10}
    )

    assert imported.state is AcquisitionState.IMPORTED, imported.message
    assert _entries(client)["total"] == 0


def test_an_unknown_file_type_is_blocked_after_an_automatic_grab(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    failed, _files = _grab_and_complete(
        client, monkeypatch, tmp_path, {"Blade.Runner.1982.xyz": 2048, "info.nfo": 10}
    )

    assert failed.state is AcquisitionState.FAILED
    assert (
        failed.message
        == "completed transfer contains no recognised video file; release blocklisted"
    )
    assert _entries(client)["total"] == 1


def test_archives_and_a_sample_are_blocked_as_no_video(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    failed, _files = _grab_and_complete(
        client,
        monkeypatch,
        tmp_path,
        {
            "release.rar": 4096,
            "release.r00": 4096,
            "release.r01": 4096,
            "release.nfo": 10,
            "Sample/x-sample.mkv": 512,
        },
    )

    assert failed.state is AcquisitionState.FAILED
    assert failed.message == (
        "completed transfer contains only a sample and no video file; release blocklisted"
    )
    assert _entries(client)["total"] == 1


def test_the_real_video_is_imported_and_never_its_sample(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    imported, files = _grab_and_complete(
        client,
        monkeypatch,
        tmp_path,
        {"Sample/x-sample.mkv": 512, "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv": 4096},
    )

    assert imported.state is AcquisitionState.IMPORTED, imported.message
    placed = next((tmp_path / "library").rglob("*.mkv"))
    assert placed.stat().st_size == 4096
    assert files[0].is_file()


def test_a_sample_the_host_cannot_see_is_not_judged_a_sample(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    held, _files = _grab_and_complete(
        client,
        monkeypatch,
        tmp_path,
        {"release.rar": 4096, "release.nfo": 10, "Sample/x-sample.mkv": -1},
    )

    assert held.state is AcquisitionState.GRABBED
    assert "does not exist on this host" in held.message
    assert _entries(client)["total"] == 0


MIB = 1024 * 1024


@pytest.mark.parametrize(
    "names",
    [
        # A video in a sample folder is a sample however small its siblings are.
        {"Samples/clip.mkv": 512, "release.nfo": 10},
        {"Sample/x-sample.mkv": 512, "release.nfo": 10},
        {"Sample/x-sample.mkv": 512, "x.srt": 10},
    ],
)
def test_a_video_in_a_sample_folder_is_blocked_not_imported(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, names: dict[str, int]
) -> None:
    """A sample was imported as the item when no larger file sat beside it."""

    failed, _files = _grab_and_complete(client, monkeypatch, tmp_path, names)

    assert failed.state is AcquisitionState.FAILED
    assert failed.message == (
        "completed transfer contains only a sample and no video file; release blocklisted"
    )
    assert _entries(client)["total"] == 1
    assert list((tmp_path / "library").rglob("*.mkv")) == []


def test_a_small_video_named_as_a_sample_is_blocked_not_imported(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The stem alone is not imported, and the same release would only fail again."""

    failed, _files = _grab_and_complete(
        client, monkeypatch, tmp_path, {"grp-title-sample.mkv": 512, "grp-title.srt": 10}
    )

    assert failed.state is AcquisitionState.FAILED
    assert (
        failed.message
        == "completed transfer contains only a video named as a sample; release blocklisted"
    )
    assert _entries(client)["total"] == 1
    assert list((tmp_path / "library").rglob("*.mkv")) == []


@pytest.mark.parametrize(
    ("series", "name"),
    [
        (False, "Movie.2020.1080p.x264-SAMPLE.mkv"),
        (True, "Breaking.Bad.S01E01.The.Sample.mkv"),
    ],
)
def test_a_title_or_group_ending_in_sample_imports_at_a_real_size(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, series: bool, name: str
) -> None:
    imported, _files = _grab_and_complete(
        client, monkeypatch, tmp_path, {name: 300 * MIB, "info.nfo": 10}, series=series
    )

    assert imported.state is AcquisitionState.IMPORTED, imported.message
    assert next((tmp_path / "library").rglob("*.mkv")).stat().st_size == 300 * MIB
    assert _entries(client)["total"] == 0


@pytest.mark.parametrize(
    ("folder", "names"),
    [
        # A title that only contains the word is not a sample folder.
        (
            "Blade.Runner.1982.1080p.BluRay.x264-GRP",
            {
                "Sample (2019)/Sample.2019.1080p.BluRay.x264-GRP.mkv": 4096,
                "Sample (2019)/Sample.2019.1080p.BluRay.x264-GRP.nfo": 10,
                "info.txt": 5,
            },
        ),
        # A client folder named samples above the transfer is not the release's.
        (
            "samples/Blade.Runner.1982.1080p.BluRay.x264-GRP",
            {"Blade.Runner.1982.mkv": 4096, "Blade.Runner.1982.nfo": 10},
        ),
        # A single-file transfer's folder is its root, so it never marks a
        # sample: the gap ADR-0046 records for a transfer wholly inside Sample/.
        ("Blade.Runner.1982.1080p.BluRay.x264-GRP", {"Sample/clip.mkv": 4096}),
    ],
)
def test_sample_folders_count_only_inside_the_transfer(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    folder: str,
    names: dict[str, int],
) -> None:
    imported, _files = _grab_and_complete(client, monkeypatch, tmp_path, names, folder=folder)

    assert imported.state is AcquisitionState.IMPORTED, imported.message
    assert next((tmp_path / "library").rglob("*.mkv")).stat().st_size == 4096
    assert _entries(client)["total"] == 0


@pytest.mark.parametrize(
    "names",
    [
        {"release.rar": 4096, "release.001": 4096, "release.002": 4096, "release.nfo": 10},
        # A lone .001 is the first split part itself.
        {"release.001": 4096, "release.nfo": 10},
    ],
)
def test_numbered_volumes_of_an_archive_are_blocked_as_no_video(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, names: dict[str, int]
) -> None:
    failed, _files = _grab_and_complete(client, monkeypatch, tmp_path, names)

    assert failed.message == "completed transfer contains no video file; release blocklisted"
    assert _entries(client)["total"] == 1


@pytest.mark.parametrize(
    "names",
    [
        {"Blade.Runner.1982.264": 4096, "info.nfo": 10},
        # An archive of another stem does not make a numbered suffix its volume.
        {"Blade.Runner.1982.264": 4096, "Subs.zip": 10},
    ],
)
def test_a_numbered_suffix_without_its_archive_is_an_unknown_type(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, names: dict[str, int]
) -> None:
    failed, _files = _grab_and_complete(client, monkeypatch, tmp_path, names)

    assert failed.state is AcquisitionState.FAILED
    assert (
        failed.message
        == "completed transfer contains no recognised video file; release blocklisted"
    )
    assert _entries(client)["total"] == 1


def test_a_record_settled_elsewhere_is_neither_failed_nor_blocked(client: TestClient) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    acquisitions = _runtime(client).acquisitions
    stale = acquisitions.get(grabbed["id"])
    # Another path settled the transfer after the import read the record.
    _runtime(client).imports._update(
        replace(stale, state=AcquisitionState.IMPORTED, message="imported")
    )

    answer = _runtime(client).imports._fail_and_block(
        stale, "completed transfer contains no video file"
    )

    assert answer.state is AcquisitionState.IMPORTED
    assert acquisitions.get(grabbed["id"]).state is AcquisitionState.IMPORTED
    assert _entries(client)["total"] == 0


def test_a_manual_grab_may_overrule_the_blocklist_without_unblocking(client: TestClient) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    _block(client, grabbed["id"], remove=True)
    listed = client.get(
        "/api/v1/releases", headers=HEADERS, params={"target": target, "items": items}
    ).json()
    blocked = next(row for row in listed if row["blocklist_id"] is not None)

    overruled = client.post(
        "/api/v1/releases/grab",
        headers=HEADERS,
        json={"candidate": blocked["id"]},
    )

    assert overruled.status_code == 201, overruled.text
    assert overruled.json()["message"].startswith(
        "grabbed over the blocklist: release is blocklisted"
    )
    assert _entries(client)["total"] == 1


def test_a_blocked_release_the_profile_also_refuses_names_both_reasons(
    client: TestClient,
) -> None:
    """Overruling the block must not hide that the profile refuses it too."""

    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    _block(client, grabbed["id"], remove=True)
    narrowed = client.put(
        "/api/v1/quality-profiles/hd",
        headers=HEADERS,
        json=PROFILE | {"groups": [["webdl-1080p"]]},
    )
    assert narrowed.status_code == 200, narrowed.text
    listed = client.get(
        "/api/v1/releases", headers=HEADERS, params={"target": target, "items": items}
    ).json()
    blocked = next(row for row in listed if row["blocklist_id"] is not None)

    assert blocked["reason"].startswith("release is blocklisted since ")
    assert blocked["reason"].endswith("; quality Bluray-1080p is not allowed by profile 'HD'")
    overruled = client.post(
        "/api/v1/releases/grab",
        headers=HEADERS,
        json={"candidate": blocked["id"]},
    )
    assert overruled.status_code == 201, overruled.text
    assert overruled.json()["message"] == f"grabbed over the blocklist: {blocked['reason']}"


def test_duplicate_blocks_and_duplicate_indexer_results_share_one_entry(
    client: TestClient,
) -> None:
    mirror = client.post(
        "/api/v1/indexers",
        headers=HEADERS,
        json={
            "key": "mirror",
            "name": "Mirror",
            "plugin_id": "example.pipeline.indexer",
            "configuration": {"endpoint": "http://mirror.invalid", "protocol": "torrent"},
        },
    )
    assert mirror.status_code == 200, mirror.text
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)

    first = _block(client, grabbed["id"])["outcomes"][0]
    second = _block(client, grabbed["id"])["outcomes"][0]

    assert first["created"] is True and second["created"] is False
    assert first["entry"]["id"] == second["entry"]["id"]
    assert _entries(client)["total"] == 1
    listed = client.get(
        "/api/v1/releases", headers=HEADERS, params={"target": target, "items": items}
    ).json()
    # The same file from both indexers: one entry refuses both answers.
    blocked = [row for row in listed if row["blocklist_id"] == first["entry"]["id"]]
    assert sorted(row["indexer"] for row in blocked) == ["indexer", "mirror"]
    assert {row["indexer"]: row["indexer_name"] for row in blocked} == {
        "indexer": "Controlled indexer",
        "mirror": "Mirror",
    }
    assert not any(row["accepted"] for row in listed)

    # A removed indexer has no name left, so the entry keeps its key.
    removed = client.delete("/api/v1/indexers/indexer", headers=HEADERS)
    assert removed.status_code == 200, removed.text
    assert _entries(client)["items"][0]["indexer_name"] == "indexer"


def test_block_and_search_is_scoped_to_the_blocked_items(client: TestClient) -> None:
    target, items = _add(client, "series", "tvdb", "81189")
    second = items[1]
    grabbed = _search(client, target, [second])

    outcome = _block(client, grabbed["id"], remove=True, search=True)["outcomes"][0]

    assert outcome["removed"] is True and outcome["removal_error"] is None
    operation = outcome["search_operation"]
    assert operation is not None and operation["items"] == [second]
    settled = _settled(client, operation["id"])
    assert settled["state"] == "completed"
    replacement = client.get(f"/api/v1/acquisitions/{settled['acquisition']}", headers=HEADERS)
    assert replacement.json()["state"] == "failed"
    assert replacement.json()["items"] == [second]


def test_block_and_search_refuses_a_second_download_beside_the_live_one(
    client: TestClient,
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    before = client.get(
        "/api/v1/search-operations", headers=HEADERS, params={"target": target}
    ).json()

    outcome = _block(client, grabbed["id"], search=True)["outcomes"][0]

    assert outcome["blocked"] is True and outcome["removed"] is False
    assert outcome["search_operation"] is None
    assert outcome["search_error"] == LIVE_TRANSFER
    assert (
        client.get("/api/v1/search-operations", headers=HEADERS, params={"target": target}).json()
        == before
    )
    assert (
        client.get(f"/api/v1/acquisitions/{grabbed['id']}", headers=HEADERS).json()["state"]
        == "grabbed"
    )


def test_a_pack_entry_is_refused_for_a_single_episode_search(client: TestClient) -> None:
    target, items = _add(client, "series", "tvdb", "81189")
    grabbed = _search(client, target, [items[1]])
    runtime = _runtime(client)
    record = runtime.acquisitions.get(grabbed["id"])
    # The same release recorded as covering the whole season, as a pack would.
    from dataclasses import replace

    runtime.blocklist.block(replace(record, item_keys=tuple(items)), "pack")
    client.delete(f"/api/v1/acquisitions/{grabbed['id']}", headers=HEADERS)

    assert _search(client, target, [items[1]])["state"] == "failed"
    assert _entries(client, target=target)["items"][0]["items"] == items


def test_client_failure_during_removal_is_visible_and_deletes_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    payload = next((tmp_path / "downloads").glob("*.mkv"))

    def refuse(_call: ScriptedCall) -> None:
        raise ActivationError("client is unreachable")

    _scripts(client)[("*", "remove")] = refuse

    outcome = _block(client, grabbed["id"], remove=True, delete_data=True)["outcomes"][0]

    assert outcome["blocked"] is True
    assert outcome["removed"] is True
    assert outcome["deleted_data"] is False
    assert outcome["detached"] == (
        "download client 'Client' removal failed: ActivationError: client is unreachable"
    )
    assert payload.is_file()


def test_block_and_search_starts_no_second_download_when_the_client_kept_the_first(
    client: TestClient,
) -> None:
    """A removal the client refused leaves its transfer possibly live."""

    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)

    def refuse(_call: ScriptedCall) -> None:
        raise ActivationError("client is unreachable")

    _scripts(client)[("*", "remove")] = refuse
    before = client.get(
        "/api/v1/search-operations", headers=HEADERS, params={"target": target}
    ).json()

    outcome = _block(client, grabbed["id"], remove=True, search=True)["outcomes"][0]

    assert outcome["blocked"] is True and outcome["removed"] is True
    assert outcome["detached"]
    assert outcome["search_operation"] is None
    assert outcome["search_error"] == CLIENT_KEPT_TRANSFER
    assert (
        client.get("/api/v1/search-operations", headers=HEADERS, params={"target": target}).json()
        == before
    )


def test_refusals_are_reported_per_acquisition(client: TestClient) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    narrow = {"key": "uhd", "name": "UHD only", "groups": [["bluray-2160p-remux"]]}
    assert client.post("/api/v1/quality-profiles", headers=HEADERS, json=narrow).status_code == 201
    assigned = client.put(
        "/api/v1/quality-profile-assignments",
        headers=HEADERS,
        json={"target": target, "profile": "uhd"},
    )
    assert assigned.status_code == 200, assigned.text
    nothing = _search(client, target, items)
    assert nothing["release"] is None

    answer = _block(client, grabbed["id"], nothing["id"], "999")

    assert (answer["blocked"], answer["failed"]) == (1, 2)
    errors = {row["acquisition"]: row["error"] for row in answer["outcomes"]}
    assert errors[grabbed["id"]] is None
    assert errors[nothing["id"]] == "this download has no release to block"
    assert errors["999"] is not None
    refused = client.post(
        "/api/v1/blocklist",
        headers=HEADERS,
        json={"acquisitions": [grabbed["id"]], "delete_data": True},
    )
    assert refused.status_code == 422
    bulk = client.post("/api/v1/blocklist/unblock", headers=HEADERS, json={"ids": ["1", "42"]})
    assert bulk.json()["missing"] == ["42"] and len(bulk.json()["removed"]) == 1


# -- compatibility --------------------------------------------------------------


def test_compat_blocklist_routes_mirror_upstream_shapes(client: TestClient) -> None:
    movie, movie_items = _add(client, "movie", "tmdb", "78")
    series, series_items = _add(client, "series", "tvdb", "81189")
    _block(client, _search(client, movie, movie_items)["id"])
    _block(client, _search(client, series, [series_items[1]])["id"])

    sonarr = client.get("/sonarr/api/v3/blocklist", headers=HEADERS)
    radarr = client.get("/radarr/api/v3/blocklist", headers=HEADERS)

    assert sonarr.status_code == 200 and radarr.status_code == 200
    paged = sonarr.json()
    assert {key: paged[key] for key in ("page", "pageSize", "sortKey", "sortDirection")} == {
        "page": 1,
        "pageSize": 10,
        "sortKey": "date",
        "sortDirection": "descending",
    }
    assert paged["totalRecords"] == 1
    record = paged["records"][0]
    assert set(record) == {
        "id",
        "seriesId",
        "episodeIds",
        "sourceTitle",
        "languages",
        "quality",
        "customFormats",
        "date",
        "protocol",
        "indexer",
        "message",
        "series",
    }
    series_id = record["series"]["id"]
    assert record["seriesId"] == series_id and len(record["episodeIds"]) == 1
    assert record["protocol"] == "torrent" and record["message"] == "Manually blocklisted"
    # Upstream reports the indexer's display name, not an identifier.
    assert record["indexer"] == "Controlled indexer"
    assert record["quality"]["quality"]["name"] == "Bluray-1080p"
    movie_record = radarr.json()["records"][0]
    assert movie_record["movieId"] == movie_record["movie"]["id"]
    assert "seriesId" not in movie_record
    by_movie = client.get(
        "/radarr/api/v3/blocklist/movie",
        headers=HEADERS,
        params={"movieId": movie_record["movieId"]},
    )
    assert [row["id"] for row in by_movie.json()] == [movie_record["id"]]
    filtered = client.get(
        "/sonarr/api/v3/blocklist", headers=HEADERS, params={"protocols": "usenet"}
    )
    assert filtered.json()["totalRecords"] == 0

    # Another surface's id is not this surface's to delete, and is ignored.
    assert (
        client.delete(f"/sonarr/api/v3/blocklist/{movie_record['id']}", headers=HEADERS).status_code
        == 200
    )
    assert radarr.json()["totalRecords"] == 1
    deleted = client.delete(f"/radarr/api/v3/blocklist/{movie_record['id']}", headers=HEADERS)
    assert deleted.status_code == 200 and deleted.content == b""
    bulk = client.request(
        "DELETE", "/sonarr/api/v3/blocklist/bulk", headers=HEADERS, json={"ids": [record["id"]]}
    )
    assert bulk.status_code == 200 and bulk.json() == {}
    assert _entries(client)["total"] == 0


def test_compat_blocklist_reads_build_only_the_parents_they_answer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Attaching parents built every title's resource in the library.
    movie, movie_items = _add(client, "movie", "tmdb", "78")
    series, series_items = _add(client, "series", "tvdb", "81189")
    _block(client, _search(client, movie, movie_items)["id"])
    _block(client, _search(client, series, [series_items[1]])["id"])
    listed_movies = client.get("/radarr/api/v3/movie", headers=HEADERS).json()
    listed_series = client.get("/sonarr/api/v3/series", headers=HEADERS).json()
    every_movie = calls_of(monkeypatch, library_reads._movies)
    every_series = calls_of(monkeypatch, library_reads._series)

    [movie_record] = client.get("/radarr/api/v3/blocklist", headers=HEADERS).json()["records"]
    [series_record] = client.get("/sonarr/api/v3/blocklist", headers=HEADERS).json()["records"]
    by_movie = client.get(
        "/radarr/api/v3/blocklist/movie",
        headers=HEADERS,
        params={"movieId": movie_record["movieId"]},
    ).json()

    assert every_movie == [] and every_series == []
    # The parent is the resource the title's own list answers, as it was.
    assert [movie_record["movie"]] == listed_movies
    assert [series_record["series"]] == listed_series
    assert by_movie == [movie_record]
    # Ordering by title reads every title, and answers the same records.
    by_title = client.get(
        "/sonarr/api/v3/blocklist", headers=HEADERS, params={"sortKey": "series.sortTitle"}
    ).json()
    assert by_title["records"] == [series_record]
    assert len(every_series) == 1


def test_compat_blocklist_keeps_the_key_of_an_indexer_since_removed(client: TestClient) -> None:
    movie, items = _add(client, "movie", "tmdb", "78")
    _block(client, _search(client, movie, items)["id"], remove=True)
    removed = client.delete("/api/v1/indexers/indexer", headers=HEADERS)
    assert removed.status_code in {200, 204}, removed.text

    [record] = client.get("/radarr/api/v3/blocklist", headers=HEADERS).json()["records"]

    assert record["indexer"] == "indexer"


def test_compat_queue_removal_blocklists_without_redownload_or_client_call(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    payload = next((tmp_path / "downloads").glob("*.mkv"))

    removals = _client_removals(client)
    operations = client.get(
        "/api/v1/search-operations", headers=HEADERS, params={"target": target}
    ).json()

    removed = client.delete(
        f"/radarr/api/v3/queue/{grabbed['id']}",
        headers=HEADERS,
        params={"removeFromClient": "false", "blocklist": "true", "skipRedownload": "true"},
    )

    assert removed.status_code == 200 and removed.content == b""
    assert removals == []
    assert payload.is_file()
    assert client.get("/api/v1/queue", headers=HEADERS).json()["items"] == []
    entry = _entries(client)["items"][0]
    assert entry["reason"] == "Manually marked as failed"
    # skipRedownload: no replacement search was submitted.
    assert (
        client.get("/api/v1/search-operations", headers=HEADERS, params={"target": target}).json()
        == operations
    )
    assert client.delete("/radarr/api/v3/queue/424242", headers=HEADERS).status_code == 404


@pytest.mark.parametrize("blocklist", ["true", "false"])
def test_compat_queue_removal_of_an_imported_entry_is_a_404_that_changes_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, blocklist: str
) -> None:
    """Imported entries have left upstream's queue, so they have no id there.

    A cleanup tool's stale read must not block a release that just imported,
    drop its record, delete its data or search for it again.
    """

    imported, files = _grab_and_complete(
        client, monkeypatch, tmp_path, {"Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv": 4096}
    )
    assert imported.state is AcquisitionState.IMPORTED, imported.message
    removals = _client_removals(client)
    operations = client.get("/api/v1/search-operations", headers=HEADERS).json()

    removed = client.delete(
        f"/radarr/api/v3/queue/{imported.id}",
        headers=HEADERS,
        params={"blocklist": blocklist, "removeFromClient": "true"},
    )

    assert removed.status_code == 404
    assert _entries(client)["total"] == 0
    assert removals == []
    assert files[0].is_file()
    assert _runtime(client).acquisitions.get(imported.id).state is AcquisitionState.IMPORTED
    assert client.get("/api/v1/search-operations", headers=HEADERS).json() == operations


def test_compat_queue_removal_waiting_on_an_import_acts_on_the_entry_as_imported(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The removal reads the entry under the lock the import holds."""

    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    payload = tmp_path / "downloads" / "Blade.Runner.1982.1080p.BluRay.x264-GRP.mkv"
    payload.parent.mkdir(parents=True, exist_ok=True)
    with payload.open("wb") as handle:
        handle.truncate(4096)
    _complete_with(client, monkeypatch, [payload])
    acquisitions = _runtime(client).acquisitions
    record = acquisitions.get(grabbed["id"])
    removal_service = _runtime(client).acquisition_removal
    real_held = removal_service.transfer_held
    waiting = Event()

    # Race seam: the removal's wait for the transfer lock, which this test
    # holds while the import commits (wrapping the public lock it races on).
    def signalling_held(*arguments: Any) -> Any:
        waiting.set()
        return real_held(*arguments)

    monkeypatch.setattr(removal_service, "transfer_held", signalling_held)
    with ThreadPoolExecutor(1) as pool:
        with real_held(record.id, record.download_client, record.handle) as same:
            assert same
            removal = pool.submit(
                client.delete,
                f"/radarr/api/v3/queue/{record.id}",
                headers=HEADERS,
                params={"blocklist": "true"},
            )
            assert waiting.wait(30), "the removal never waited for the transfer lock"
            imported = _runtime(client).imports.import_completed(record.id)
        removed = removal.result(timeout=10)

    assert imported.state is AcquisitionState.IMPORTED, imported.message
    assert removed.status_code == 404
    assert _entries(client)["total"] == 0
    assert acquisitions.get(record.id).state is AcquisitionState.IMPORTED


def test_compat_queue_removal_defaults_remove_from_client_with_data(client: TestClient) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    removals = _client_removals(client)

    bulk = client.request(
        "DELETE",
        "/radarr/api/v3/queue/bulk",
        headers=HEADERS,
        json={"ids": [int(grabbed["id"]), 9999]},
    )

    assert bulk.status_code == 200 and bulk.json() == {}
    assert removals == [True]
    assert _entries(client)["total"] == 0


def test_compat_blocklisted_entry_that_cannot_be_removed_is_not_a_404(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("store is busy")

    # Owns the route's answer to a refusal from the service. A database failure answers
    # differently; see the tests below.
    monkeypatch.setattr(_runtime(client).acquisition_removal, "remove", refuse)

    removed = client.delete(
        f"/radarr/api/v3/queue/{grabbed['id']}",
        headers=HEADERS,
        params={"blocklist": "true", "skipRedownload": "true"},
    )

    assert removed.status_code == 400
    assert "store is busy" in removed.json()[0]["errorMessage"]
    assert _entries(client)["total"] == 1
    bulk = client.request(
        "DELETE",
        "/radarr/api/v3/queue/bulk",
        headers=HEADERS,
        params={"blocklist": "true", "skipRedownload": "true"},
        json={"ids": [int(grabbed["id"])]},
    )
    assert bulk.status_code == 200 and bulk.json() == {}


def _failing_answers(client: TestClient) -> TestClient:
    """The same running host, answering a failed request instead of raising it."""

    return TestClient(client.app, raise_server_exceptions=False)


def _queued(client: TestClient) -> list[str]:
    return [row["id"] for row in client.get("/api/v1/queue", headers=HEADERS).json()["items"]]


def _upstream_failure(answer: Any) -> None:
    """Radarr's error pipeline: 500 with a JSON ``ErrorModel``, nothing of the cause."""

    assert answer.status_code == 500
    assert answer.headers["content-type"].startswith("application/json")
    assert answer.json() == {"message": "Internal Server Error"}
    # The same pipeline as a validation failure, so the same quirky headers.
    assert answer.headers["cache-control"] == "no-cache,no-store"
    assert answer.headers["server"] == "Kestrel"


def test_compat_queue_removal_whose_block_fails_changes_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    removals = _client_removals(client)
    refuse_writes(tmp_path / "library.db", "release_blocklist", "database write failed")

    answer = _failing_answers(client).delete(
        f"/radarr/api/v3/queue/{grabbed['id']}",
        headers=HEADERS,
        params={"blocklist": "true", "skipRedownload": "true"},
    )

    _upstream_failure(answer)
    assert removals == []
    assert _queued(client) == [grabbed["id"]]
    assert _entries(client)["total"] == 0


def test_compat_queue_removal_whose_record_cannot_be_dropped_can_be_retried(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    removals = _client_removals(client)
    database = tmp_path / "library.db"
    refuse_writes(database, "acquisitions", "database write failed", events=("DELETE",))
    remove = partial(
        _failing_answers(client).delete,
        f"/radarr/api/v3/queue/{grabbed['id']}",
        headers=HEADERS,
        params={"blocklist": "true", "skipRedownload": "true"},
    )

    _upstream_failure(remove())

    # The client has already been told to delete, but the block and the record survive,
    # so the same request can finish the removal.
    assert _queued(client) == [grabbed["id"]]
    assert _entries(client)["total"] == 1

    allow_writes(database, "acquisitions")
    retried = remove()

    assert retried.status_code == 200 and retried.content == b""
    assert _queued(client) == []
    assert _entries(client)["total"] == 1
    assert removals == [True, True]


def test_compat_queue_removal_holds_when_only_the_replacement_search_fails(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    # Upstream only queues its redownload, so that failure never reaches this answer.
    # A missing table is a real OperationalError, which reserving never retries.
    with closing(sqlite3.connect(tmp_path / "library.db")) as connection, connection:
        connection.execute("ALTER TABLE search_reservations RENAME TO unavailable")

    answer = _failing_answers(client).delete(
        f"/radarr/api/v3/queue/{grabbed['id']}",
        headers=HEADERS,
        params={"blocklist": "true"},
    )

    assert answer.status_code == 200 and answer.content == b""
    assert _queued(client) == []
    assert _entries(client)["total"] == 1


def test_a_native_block_reports_a_search_that_could_not_be_saved_without_its_sql(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    with closing(sqlite3.connect(tmp_path / "library.db")) as connection, connection:
        connection.execute("ALTER TABLE search_reservations RENAME TO unavailable")

    [outcome] = _block(client, grabbed["id"], remove=True, search=True)["outcomes"]

    assert outcome["removed"] is True
    assert outcome["search_error"] == SEARCH_NOT_SAVED
    assert _queued(client) == []


@pytest.mark.parametrize(
    ("table", "events", "when", "delete_data"),
    [
        ("release_blocklist", ("INSERT", "UPDATE"), "NEW.acquisition_id = {id}", False),
        ("acquisitions", ("DELETE",), "OLD.id = {id}", False),
        ("acquisitions", ("DELETE",), "OLD.id = {id}", True),
    ],
    ids=["block", "removal", "removal-with-data"],
)
def test_a_native_bulk_block_attempts_and_reports_every_selection_through_a_database_failure(
    client: TestClient,
    tmp_path: Path,
    table: str,
    events: tuple[str, ...],
    when: str,
    delete_data: bool,
) -> None:
    movie, movie_items = _add(client, "movie", "tmdb", "78")
    show, show_items = _add(client, "series", "tvdb", "81189")
    failing = _search(client, movie, movie_items)
    other = _search(client, show, show_items[:1])
    refuse_writes(
        tmp_path / "library.db",
        table,
        "database write failed",
        events=events,
        when=when.format(id=int(failing["id"])),
    )
    removals = _client_removals(client)

    answer = _block(client, failing["id"], other["id"], remove=True, delete_data=delete_data)

    refused, blocked = answer["outcomes"]
    assert (refused["acquisition"], blocked["acquisition"]) == (failing["id"], other["id"])
    assert blocked["blocked"] is True and blocked["removed"] is True
    if table == "release_blocklist":
        assert refused["blocked"] is False
        assert refused["error"] == BLOCK_NOT_SAVED
        # Nothing was blocked, so its client was never told.
        assert removals == [delete_data]
    else:
        # The client acted before the record failed to go, and the answer says so.
        assert refused["blocked"] is True and refused["removed"] is False
        assert refused["removal_error"] == (
            REMOVAL_NOT_SAVED_DATA_DELETED if delete_data else REMOVAL_NOT_SAVED_CLIENT_TOLD
        )
        assert removals == [delete_data, delete_data]
    assert _queued(client) == [failing["id"]]


def test_a_native_failure_keeps_its_own_plain_answer(client: TestClient, tmp_path: Path) -> None:
    with closing(sqlite3.connect(tmp_path / "library.db")) as connection, connection:
        connection.execute("ALTER TABLE release_blocklist RENAME TO unavailable")

    answer = _failing_answers(client).get("/api/v1/blocklist", headers=HEADERS)

    assert answer.status_code == 500
    assert answer.text == "Internal Server Error"


def test_compat_queue_blocklist_redownloads_by_default(client: TestClient) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    before = client.get(
        "/api/v1/search-operations", headers=HEADERS, params={"target": target}
    ).json()

    removed = client.delete(
        f"/radarr/api/v3/queue/{grabbed['id']}", headers=HEADERS, params={"blocklist": "true"}
    )

    assert removed.status_code == 200
    after = client.get(
        "/api/v1/search-operations", headers=HEADERS, params={"target": target}
    ).json()
    assert len(after) == len(before) + 1
    replacement = _settled(client, after[0]["id"])
    # The redownload obeys the entry it just created.
    failed = client.get(f"/api/v1/acquisitions/{replacement['acquisition']}", headers=HEADERS)
    assert failed.json()["state"] == "failed"
