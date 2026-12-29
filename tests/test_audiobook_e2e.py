"""One person's audiobooks from search to recovery, through the running host.

The catalog is the built-in Audible provider against a stubbed Audible server.
The rules each step rests on are pinned beside their code; this follows two
recordings of one book all the way through.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any, ClassVar, cast
from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from solarr.api import create_app
from solarr.default_sources import DEFAULT_SOURCES_MARKER
from solarr.plugins import HostPlugins, discover_metadata_providers
from solarr.routes.kernel import Runtime
from solarr.storage import HostSettingsStore, create_library_engine
from solarr_plugin_api import Release

from . import test_audiobook_host as recording
from .conftest import QuietHandler, entry_point, serve

HEADERS = {"X-Api-Key": "api-secret"}
BRICK = "B002V1OF70"
CAST = "B00CAST0001"


def _product(asin: str, narrators: tuple[str, ...]) -> dict[str, object]:
    return {
        "asin": asin,
        "title": "Dune",
        "authors": [{"name": "Frank Herbert"}],
        "narrators": [{"name": name} for name in narrators],
        "format_type": "unabridged",
        "language": "english",
        "release_date": "2007-01-02",
        "runtime_length_min": 1262,
        "content_delivery_type": "SinglePartBook",
        "series": [{"asin": "B00DUNE", "title": "Dune", "sequence": "1"}],
    }


_PRODUCTS = (_product(BRICK, ("Scott Brick",)), _product(CAST, ("Full Cast",)))


class _Audible(QuietHandler):
    routes: ClassVar[dict[str, dict[str, object]]] = {
        "/1.0/catalog/products": {"products": list(_PRODUCTS)},
        **{f"/1.0/catalog/products/{item['asin']}": {"product": item} for item in _PRODUCTS},
    }

    def do_GET(self) -> None:
        body = type(self).routes.get(urlsplit(self.path).path)
        payload = json.dumps(body if body is not None else {}).encode()
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def audible_url() -> Iterator[str]:
    with serve(_Audible) as url:
        yield url


def _plugins() -> HostPlugins:
    """The real Audible plugin, with the recording indexer and download client."""

    return replace(
        recording._plugins(),
        metadata_providers=discover_metadata_providers(
            (
                entry_point(
                    "audible", "solarr.builtins.audible:definition", "solarr.metadata_providers"
                ),
            )
        ),
    )


def _get(client: TestClient, path: str, **params: str) -> Any:
    response = client.get(path, headers=HEADERS, params=params)
    assert response.status_code == 200, (path, response.text)
    return response.json()


def _post(client: TestClient, path: str, body: object, expected: int = 200) -> Any:
    response = client.post(path, headers=HEADERS, json=body)
    assert response.status_code == expected, (path, response.text)
    return response.json()


def _files(client: TestClient) -> dict[str, dict[str, Any]]:
    return {one["target"]: one for one in _get(client, "/api/v1/item-files")}


def _runtime(client: TestClient) -> Runtime:
    return cast(Runtime, cast(FastAPI, client.app).state.runtime)


def test_two_recordings_of_a_book_from_search_to_a_restored_chapter(
    tmp_path: Path, audible_url: str
) -> None:
    recording._reset_recordings()
    database = tmp_path / "library.db"
    recording._configure_providers(database)
    engine = create_library_engine(database)
    try:
        # Sources are added by hand below, so none of them is the real Audible.
        HostSettingsStore(engine).set(DEFAULT_SOURCES_MARKER, "true")
    finally:
        engine.dispose()
    library = tmp_path / "library"
    library.mkdir()
    source = tmp_path / "incoming"

    def app() -> TestClient:
        return TestClient(
            create_app(database, "api-secret", library_root=library, plugins=_plugins())
        )

    with app() as client:
        _post(
            client,
            "/api/v1/metadata-providers",
            {
                "key": "audible",
                "name": "Audible",
                "plugin_id": "org.solarr.audible",
                "config_schema_version": 1,
                "configuration": {"region": "com", "base_url": audible_url},
            },
        )

        _post(client, "/api/v1/root-folders", {"path": str(library)}, 201)

        # 1. Discover: two recordings, told apart by who reads them.
        found = _get(client, "/api/v1/metadata/search", query="Dune", kind="audiobook")
        assert [hit["narrators"] for hit in found["candidates"]] == [
            ["Scott Brick"],
            ["Full Cast"],
        ]

        # 2. A profile for audiobooks, then both recordings.
        _post(
            client,
            "/api/v1/quality-profiles",
            {
                "key": "spoken",
                "name": "Spoken",
                "domain": "audiobook",
                "groups": [["mp3-low", "mp3-standard", "mp3-high"], ["m4b-standard", "m4b-high"]],
            },
            201,
        )
        targets: list[str] = []
        for hit in found["candidates"]:
            added = _post(
                client,
                "/api/v1/library",
                {
                    "kind": "audiobook",
                    "namespace": hit["namespace"],
                    "id": hit["id"],
                    "root_folder": str(library),
                    "profile": "spoken",
                },
                201,
            )
            targets.append(added["target"])
        brick, cast_recording = targets
        assert brick != cast_recording

        # 3. Import one file for one recording and forty chapters for the other.
        single = source / "Dune.m4b"
        chapters = [source / "Dune" / f"{n:02} - Dune.mp3" for n in range(1, 41)]
        chapters[0].parent.mkdir(parents=True)
        single.write_bytes(b"the whole book")
        for number, path in enumerate(chapters, 1):
            path.write_bytes(f"chapter {number}".encode())
        book_folder = library / "Frank Herbert" / "Dune"
        brick_folder = book_folder / "01 - Dune {Scott Brick}"
        cast_folder = book_folder / "01 - Dune {Full Cast}"
        # What Audiobookshelf or a person keeps beside a book.
        cast_folder.mkdir(parents=True)
        unmanaged = {cast_folder / "cover.jpg": b"art", cast_folder / "metadata.json": b"{}"}
        for path, content in unmanaged.items():
            path.write_bytes(content)

        outcome = _post(
            client,
            "/api/v1/manual-import",
            {
                "folder": str(source),
                "files": [
                    {"path": "Dune.m4b", "target": brick, "item_keys": ["default"]},
                    {
                        "path": "Dune/01 - Dune.mp3",
                        "target": cast_recording,
                        "item_keys": ["default"],
                    },
                ],
            },
        )
        assert [result["status"] for result in outcome["results"]] == ["imported"] * 2, outcome

        # 4. The Audiobookshelf layout; what was beside the book is left alone.
        m4b = brick_folder / "Dune.m4b"
        parts = [cast_folder / f"{n:02} - Dune.mp3" for n in range(1, 41)]
        assert m4b.read_bytes() == b"the whole book"
        assert [path.read_bytes() for path in parts] == [path.read_bytes() for path in chapters]
        assert {path: path.read_bytes() for path in unmanaged} == unmanaged
        assert all(path.is_file() for path in (single, *chapters))
        assert sorted(cast_folder.iterdir()) == sorted([*parts, *unmanaged])

        previews = {}
        for target in targets:
            owner, key = target.split("/")
            operation = _post(
                client,
                "/api/v1/file-organization/preview",
                {"target": {"owner": owner, "key": key}},
            )
            previews[target] = operation["entries"]
        assert [(entry["status"], entry["source"]) for entry in previews[brick]] == [
            ("unchanged", str(m4b))
        ]
        [blocked] = previews[cast_recording]
        assert (blocked["status"], blocked["message"]) == (
            "blocked",
            "organizing an item of several files is not supported yet",
        )
        stored = _files(client)
        titles = {target: _get(client, f"/api/v1/library/{target}") for target in targets}

    with app() as client:
        # 5. A restart keeps the titles, every part, their quality and metadata.
        assert _files(client) == stored
        assert {target: _get(client, f"/api/v1/library/{target}") for target in targets} == titles
        book = stored[cast_recording]
        assert [part["path"] for part in book["parts"]] == [str(path) for path in parts]
        assert (stored[brick]["quality"], book["quality"]) == ("m4b-standard", "mp3-standard")

        # 6. A chapter goes missing, is noticed, and comes back.
        lost = parts[16]
        content = lost.read_bytes()
        lost.unlink()
        _post(client, f"/api/v1/library/{cast_recording}/refresh", {})
        book = _files(client)[cast_recording]
        assert book["incomplete"] is True
        assert [part["path"] for part in book["parts"] if part["missing"]] == [str(lost)]
        assert len(book["parts"]) == 40
        assert _get(client, f"/api/v1/library/{cast_recording}")["monitored"] is True
        lost.write_bytes(content)
        _post(client, f"/api/v1/library/{cast_recording}/refresh", {})
        book = _files(client)[cast_recording]
        assert book["incomplete"] is False
        assert not any(part["missing"] for part in book["parts"])

        # 7. Switched off, nothing searches for them; the *arr surfaces never show them.
        client.put(
            "/api/v1/media-kinds/audiobook", headers=HEADERS, json={"enabled": False}
        ).raise_for_status()
        runtime = _runtime(client)
        recording._FEED_RELEASES = (
            Release(
                "Dune.1965.Unabridged.M4B",
                "http://feed.invalid/t/dune.torrent",
                protocol="torrent",
                categories=(3030,),
            ),
        )
        runtime.search_sweep.run()
        assert runtime.upgrades.run() == ()
        runtime.rss_sync.run()
        assert recording._SEARCH_QUERIES == []
        assert recording._GRABBED == []
        assert runtime.acquisitions.list(rejections=True) == ()
        for surface, listing in (("sonarr", "series"), ("radarr", "movie")):
            assert _get(client, f"/{surface}/api/v3/{listing}") == []
            for resource in ("qualityprofile", "customformat"):
                assert "Spoken" not in json.dumps(_get(client, f"/{surface}/api/v3/{resource}"))
