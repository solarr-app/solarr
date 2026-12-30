from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn, cast

import pytest
from fastapi.testclient import TestClient

from solarr.api import app as api
from solarr.api import kernel
from solarr.api.root_folders import directory_listing
from solarr.api.root_folders.directory_listing import DirectoryBrowser

HEADERS = {"X-Api-Key": "api-secret"}


def _app(database: Path, directories: DirectoryBrowser):
    app = api.create_app(database, "api-secret")
    app.dependency_overrides[kernel.runtime_of] = lambda: cast(
        kernel.Runtime, SimpleNamespace(directories=directories)
    )
    return app


def test_directory_browser_lists_only_directories_and_ignores_broken_links(
    tmp_path: Path,
) -> None:
    (tmp_path / "Zulu").mkdir()
    (tmp_path / "alpha").mkdir()
    (tmp_path / "a-file.txt").write_text("not a directory")
    (tmp_path / "linked").symlink_to(tmp_path / "alpha", target_is_directory=True)
    (tmp_path / "broken").symlink_to(tmp_path / "missing", target_is_directory=True)

    listing = DirectoryBrowser(tmp_path).list()

    assert listing.path == str(tmp_path)
    assert listing.parent == str(tmp_path.parent)
    assert [(entry.name, entry.path) for entry in listing.directories] == [
        ("alpha", str(tmp_path / "alpha")),
        ("linked", str(tmp_path / "linked")),
        ("Zulu", str(tmp_path / "Zulu")),
    ]
    assert listing.truncated is False


def test_directory_browser_bounds_its_response(tmp_path: Path) -> None:
    for name in ("one", "two", "three"):
        (tmp_path / name).mkdir()

    listing = DirectoryBrowser(limit=2).list(str(tmp_path))

    assert len(listing.directories) == 2
    assert listing.truncated is True


def test_directory_browser_skips_non_utf8_names_without_hiding_valid_peers(
    tmp_path: Path,
) -> None:
    (tmp_path / "visible").mkdir()
    os.mkdir(os.fsencode(tmp_path) + b"/bad-\xff")

    listing = DirectoryBrowser().list(str(tmp_path))

    assert [(entry.name, entry.path) for entry in listing.directories] == [
        ("visible", str(tmp_path / "visible"))
    ]
    assert listing.truncated is True

    client = TestClient(_app(tmp_path / "library.db", DirectoryBrowser()))
    response = client.get(
        "/api/v1/filesystem/directories", headers=HEADERS, params={"path": str(tmp_path)}
    )

    assert response.status_code == 200
    assert response.json()["directories"] == [
        {"name": "visible", "path": str(tmp_path / "visible")}
    ]
    assert response.json()["truncated"] is True


def test_directory_browser_rejects_non_utf8_requested_path(tmp_path: Path) -> None:
    with pytest.raises(directory_listing.InvalidDirectoryPath):
        DirectoryBrowser().list(f"{tmp_path}/bad-\udcff")


def test_directory_api_is_authenticated_and_defaults_to_library_root(tmp_path: Path) -> None:
    library_root = tmp_path / "media"
    (library_root / "movies").mkdir(parents=True)
    app = _app(tmp_path / "library.db", DirectoryBrowser(library_root))

    client = TestClient(app)
    unauthenticated = client.get("/api/v1/filesystem/directories")
    response = client.get("/api/v1/filesystem/directories", headers=HEADERS)

    assert unauthenticated.status_code == 401
    assert response.status_code == 200
    assert response.json() == {
        "path": str(library_root),
        "parent": str(library_root.parent),
        "directories": [{"name": "movies", "path": str(library_root / "movies")}],
        "writable": True,
        "truncated": False,
    }


def test_browsing_opens_on_what_is_left_of_a_removed_library_root(tmp_path: Path) -> None:
    # A production host still starts with --library-root naming a directory
    # removed when its content moved under root folders elsewhere; Browse then
    # opened on a 404 with nowhere to go.
    (tmp_path / "media" / "movies").mkdir(parents=True)
    browser = DirectoryBrowser(tmp_path / "media" / "solarr" / "gone")

    listing = browser.list()

    assert listing.path == str(tmp_path / "media")
    assert [entry.name for entry in listing.directories] == ["movies"]
    # A path someone asked for by name is still reported missing.
    with pytest.raises(FileNotFoundError):
        browser.list(str(tmp_path / "media" / "solarr"))


def test_directory_api_rejects_invalid_and_unavailable_paths(tmp_path: Path) -> None:
    file_path = tmp_path / "file.txt"
    file_path.write_text("content")
    app = _app(tmp_path / "library.db", DirectoryBrowser())

    client = TestClient(app)
    relative = client.get(
        "/api/v1/filesystem/directories", headers=HEADERS, params={"path": "relative"}
    )
    missing = client.get(
        "/api/v1/filesystem/directories",
        headers=HEADERS,
        params={"path": str(tmp_path / "missing")},
    )
    file_response = client.get(
        "/api/v1/filesystem/directories",
        headers=HEADERS,
        params={"path": str(file_path)},
    )

    assert relative.status_code == 422
    assert relative.json() == {"detail": "path must be an absolute filesystem path"}
    assert missing.status_code == 404
    assert missing.json() == {"detail": "directory does not exist"}
    assert file_response.status_code == 422
    assert file_response.json() == {"detail": "path is not a directory"}


def test_directory_api_sanitizes_permission_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def denied(_path: object) -> NoReturn:
        raise PermissionError("private host detail")

    app = _app(tmp_path / "library.db", DirectoryBrowser())
    monkeypatch.setattr(directory_listing.os, "scandir", denied)

    client = TestClient(app)
    response = client.get(
        "/api/v1/filesystem/directories", headers=HEADERS, params={"path": str(tmp_path)}
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "directory cannot be read"}
    assert "private host detail" not in response.text


def test_non_utf8_regular_files_do_not_mark_directory_listing_partial(tmp_path: Path) -> None:
    (tmp_path / "visible").mkdir()
    with open(os.fsencode(tmp_path) + b"/file-\xff", "wb"):
        pass

    listing = DirectoryBrowser(tmp_path).list()

    assert [entry.name for entry in listing.directories] == ["visible"]
    assert listing.truncated is False
