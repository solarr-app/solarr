"""Finished downloads no library file uses, listed and removed (ADR-0071 Decision 6).

Driven through a whole host over the pipeline client, whose transfers are real
files: "used" is decided by the bytes on disk, not by what the host recorded.
"""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from solarr.acquisition.unused_transfers import NOT_OWN, UNSCOPED, UNSEEN, _unseen
from solarr.files.records import ItemFilePart, header_of
from solarr.plugins.channel import ScriptedCall
from solarr.queue import AcquisitionState

from .test_blocklist import HEADERS, _add, _runtime, _scripts, _search
from .test_blocklist import client as client  # noqa: PLC0414 -- re-exported fixture


def _unused(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/v1/download-transfers/unused", headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def _remove(client: TestClient, *transfers: tuple[str, str]) -> dict[str, Any]:
    response = client.post(
        "/api/v1/download-transfers/remove",
        headers=HEADERS,
        json={"transfers": [{"client": c, "handle": h} for c, h in transfers]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _imported(client: TestClient, tmp_path: Path) -> tuple[str, str, Path, Path]:
    """One imported movie: its entry, handle, transfer payload and library file."""

    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    imported = _runtime(client).imports.import_completed(grabbed["id"])
    assert imported.state is AcquisitionState.IMPORTED, imported.message
    assert imported.handle is not None
    payload = next((tmp_path / "downloads").glob("*.mkv"))
    return grabbed["id"], imported.handle, payload, Path(imported.files[0])


def _copied(library_file: Path) -> None:
    """The library keeps its own copy, as an import across filesystems does."""

    data = library_file.read_bytes()
    library_file.unlink()
    library_file.write_bytes(data)


def test_a_transfer_the_library_hardlinks_is_in_use(client: TestClient, tmp_path: Path) -> None:
    _imported(client, tmp_path)

    assert _unused(client) == {"transfers": [], "unlisted": []}


def test_a_transfer_still_downloading_for_an_entry_is_not_listed(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    _search(client, target, items)

    assert _unused(client)["transfers"] == []


def test_a_copied_import_leaves_its_transfer_unused_and_removable(
    client: TestClient, tmp_path: Path
) -> None:
    acquisition, handle, payload, library_file = _imported(client, tmp_path)
    _copied(library_file)

    listed = _unused(client)["transfers"]

    assert listed == [
        {
            "client": "client",
            "client_name": "Client",
            "handle": handle,
            "name": None,
            "size": None,
            "ratio": None,
            "seed_goal_met": True,
            "acquisition": acquisition,
        }
    ]

    answer = _remove(client, ("client", handle))

    assert answer == {
        "removed": 1,
        "failed": 0,
        "outcomes": [{"client": "client", "handle": handle, "removed": True, "error": None}],
    }
    assert not payload.exists()
    assert library_file.is_file()
    assert _unused(client)["transfers"] == []
    entry = _runtime(client).acquisitions.get(acquisition)
    assert entry.handle is None


def test_a_transfer_whose_entry_was_cleared_is_unused_with_no_entry(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    handle = _runtime(client).acquisitions.get(grabbed["id"]).handle
    # Cleared without telling the client, as an *arr client can ask: the
    # transfer finishes on its own.
    removed = client.delete(
        f"/radarr/api/v3/queue/{grabbed['id']}",
        headers=HEADERS,
        params={"removeFromClient": "false", "blocklist": "false"},
    )
    assert removed.status_code == 200, removed.text
    assert next((tmp_path / "downloads").glob("*.mkv")).is_file()

    listed = _unused(client)["transfers"]

    assert [(row["handle"], row["acquisition"]) for row in listed] == [(handle, None)]


def test_removal_checks_each_transfer_again_and_answers_every_one(
    client: TestClient, tmp_path: Path
) -> None:
    _acquisition, handle, payload, _library = _imported(client, tmp_path)

    # Listed as unused by nobody: the library hardlinks it.
    answer = _remove(client, ("client", handle), ("client", "f" * 40))

    assert answer["removed"] == 0 and answer["failed"] == 2
    assert [outcome["error"] for outcome in answer["outcomes"]] == [
        "a library file uses it",
        NOT_OWN,
    ]
    assert payload.is_file()


def test_removal_never_reaches_a_download_the_client_does_not_list_as_its_own(
    client: TestClient, tmp_path: Path
) -> None:
    _acquisition, handle, payload, library_file = _imported(client, tmp_path)
    _copied(library_file)

    def another_category(_call: ScriptedCall) -> object:
        # The finished transfer is there, but in another application's category.
        listed: list[object] = []
        return listed

    _scripts(client)[("*", "transfers")] = another_category

    answer = _remove(client, ("client", handle))

    assert answer["outcomes"] == [
        {"client": "client", "handle": handle, "removed": False, "error": NOT_OWN}
    ]
    assert payload.is_file()


def test_removal_from_a_client_that_cannot_say_which_are_its_own_is_refused(
    client: TestClient, tmp_path: Path
) -> None:
    _acquisition, handle, payload, library_file = _imported(client, tmp_path)
    _copied(library_file)

    def unscoped(_call: ScriptedCall) -> object:
        return None

    _scripts(client)[("*", "transfers")] = unscoped

    answer = _remove(client, ("client", handle))

    assert [outcome["error"] for outcome in answer["outcomes"]] == [UNSCOPED]
    assert payload.is_file()


@pytest.mark.parametrize(
    "reported",
    [
        # The client's save path is mounted elsewhere: it names files Solarr
        # cannot stat, so whether the library hardlinks them is unknown.
        "/elsewhere/Release/file.mkv",
        # A job folder Solarr cannot see reports no files at all.
        "",
    ],
)
def test_a_transfer_whose_files_the_host_cannot_see_is_neither_listed_nor_removed(
    client: TestClient, tmp_path: Path, reported: str
) -> None:
    _acquisition, handle, payload, library_file = _imported(client, tmp_path)
    _copied(library_file)
    (tmp_path / "downloads" / f"{handle}.transfer").write_text(reported)

    listing = _unused(client)
    answer = _remove(client, ("client", handle))

    assert listing == {
        "transfers": [],
        "unlisted": [{"client": "client", "client_name": "Client", "reason": _unseen(1)}],
    }
    assert [outcome["error"] for outcome in answer["outcomes"]] == [UNSEEN]
    assert payload.is_file()


def test_a_broken_link_does_not_hide_whether_a_transfer_is_used(
    client: TestClient, tmp_path: Path
) -> None:
    _acquisition, handle, payload, library_file = _imported(client, tmp_path)
    link = payload.with_name("cover.jpg")
    link.symlink_to(tmp_path / "missing.jpg")
    (tmp_path / "downloads" / f"{handle}.transfer").write_text(f"{link}\n{payload}")

    assert _unused(client) == {"transfers": [], "unlisted": []}

    _copied(library_file)
    assert [row["handle"] for row in _unused(client)["transfers"]] == [handle]

    # Nothing but the link: what the download holds is not known.
    (tmp_path / "downloads" / f"{handle}.transfer").write_text(str(link))
    assert _unused(client)["unlisted"][0]["reason"] == _unseen(1)


def test_a_transfer_linked_to_a_mount_that_is_away_stays_in_use(
    client: TestClient, tmp_path: Path
) -> None:
    _acquisition, handle, payload, library_file = _imported(client, tmp_path)
    _copied(library_file)
    away = tmp_path / "mount" / "movie.mkv"
    library_file.unlink()
    library_file.symlink_to(away)
    link = payload.with_name("linked.mkv")
    link.symlink_to(away)
    (tmp_path / "downloads" / f"{handle}.transfer").write_text(f"{link}\n{payload}")

    assert _unused(client) == {"transfers": [], "unlisted": []}


def test_a_client_that_cannot_say_which_downloads_are_its_own_is_named(
    client: TestClient, tmp_path: Path
) -> None:
    _acquisition, _handle, _payload, library_file = _imported(client, tmp_path)
    _copied(library_file)

    def unscoped(_call: ScriptedCall) -> object:
        return None

    _scripts(client)[("*", "transfers")] = unscoped

    assert _unused(client) == {
        "transfers": [],
        "unlisted": [{"client": "client", "client_name": "Client", "reason": UNSCOPED}],
    }


def test_an_empty_or_repeated_selection_is_refused(client: TestClient) -> None:
    empty = client.post(
        "/api/v1/download-transfers/remove", headers=HEADERS, json={"transfers": []}
    )
    repeated = client.post(
        "/api/v1/download-transfers/remove",
        headers=HEADERS,
        json={"transfers": [{"client": "client", "handle": "a"}] * 2},
    )
    reader = client.post("/api/v1/download-transfers/remove", json={"transfers": []})

    assert empty.status_code == 422
    assert repeated.status_code in {400, 422}
    assert "unique" in repeated.text
    assert reader.status_code == 401


def test_unused_transfers_treats_transfer_as_used_when_only_part_39_is_hardlinked(
    client: TestClient, tmp_path: Path
) -> None:
    _acquisition, handle, payload, library_file = _imported(client, tmp_path)
    _copied(library_file)
    files = _runtime(client).item_files
    [recorded] = files.list()
    parts = []
    for number in range(1, 41):
        chapter = library_file.parent / f"{number:02}.mp3"
        if number == 39:
            os.link(payload, chapter)
        else:
            chapter.write_bytes(b"chapter")
        parts.append(ItemFilePart(str(chapter), position=number - 1))
    path, size = header_of(parts)
    files.record(replace(recorded, path=path, size=size, parts=tuple(parts)))

    assert _unused(client)["transfers"] == []
    [answer] = _remove(client, ("client", handle))["outcomes"]
    assert answer["error"] == "a library file uses it"
    assert payload.is_file()
