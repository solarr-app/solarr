"""A media kind can be switched off, and audiobooks start off."""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.cli import _on_database
from solarr.events import MediaKindSwitched
from solarr.library.media_types import OPTIONAL_OWNERS
from solarr.library.removals import (
    LibraryRemoval,
    RemovalTitle,
    RemovalTitleState,
    listed_removals,
)
from solarr.media import LibraryTarget
from solarr.media_kinds import MediaKindDisabled
from solarr.quality.definitions import DEFAULT_PROFILE
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr.storage.quality import QualityProfileStore
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    MetadataCandidate,
    MetadataIdentifier,
    MetadataKind,
    Release,
)

from . import test_audiobook_host as host
from .conftest import enable_audiobooks

HEADERS = host.HEADERS
NOW = host.NOW
ENABLED_KEY = "media_kind.enabled.audiobook"
OFF = "Audiobooks are turned off"


def _switch(client: TestClient, on: bool, owner: str = "audiobook") -> None:
    response = client.put(f"/api/v1/media-kinds/{owner}", headers=HEADERS, json={"enabled": on})
    assert response.status_code == 200, response.text
    assert response.json()["enabled"] is on


def _kinds(client: TestClient) -> dict[str, tuple[bool, bool]]:
    response = client.get("/api/v1/media-kinds", headers=HEADERS)
    assert response.status_code == 200, response.text
    return {row["id"]: (row["enabled"], row["optional"]) for row in response.json()}


def _setting(database: Path) -> str | None:
    with sqlite3.connect(database) as connection:
        row = connection.execute(
            "SELECT value FROM host_settings WHERE setting_key = ?", (ENABLED_KEY,)
        ).fetchone()
    return None if row is None else str(row[0])


def _runtime(app: FastAPI) -> Runtime:
    return cast(Runtime, app.state.runtime)


def _app(database: Path) -> FastAPI:
    return create_app(database, "api-secret", plugins=host._plugins())


def test_audiobooks_are_off_on_a_new_host(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    with TestClient(_app(database)) as client:
        assert _kinds(client) == {
            "movie": (True, False),
            "tv": (True, False),
            "audiobook": (False, True),
        }
        # A kind that is off is not named among those without a source either.
        search = client.get(
            "/api/v1/metadata/search", headers=HEADERS, params={"query": "dune"}
        ).json()
        assert {row["kind"] for row in search["unavailable"]} == {"movie", "series"}
        _switch(client, True)
        assert _kinds(client)["audiobook"] == (True, True)
    # Read back at the next start.
    with TestClient(_app(database)) as client:
        assert _kinds(client)["audiobook"] == (True, True)
        _switch(client, False)
    with TestClient(_app(database)) as client:
        assert _kinds(client)["audiobook"] == (False, True)


@pytest.mark.parametrize("held", [True, False])
def test_upgrade_turns_audiobooks_on_only_where_the_library_holds_one(
    tmp_path: Path, held: bool
) -> None:
    host._reset_recordings()
    database = tmp_path / "library.db"
    enable_audiobooks(database)
    app = _app(database)
    with TestClient(app):
        if held:
            host._seed_dune_pair(app, tmp_path / "library")
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM host_settings WHERE setting_key = ?", (ENABLED_KEY,))
        connection.execute(
            "UPDATE alembic_version SET version_num = '0066_audiobook_indexer_categories'"
        )

    migrate(database)

    assert _setting(database) == ("true" if held else None)


def _item(app: FastAPI, target: LibraryTarget) -> str:
    return _runtime(app).reads.presence(target).items[0].presentation.item.key


def _record(app: FastAPI, root: Path) -> tuple[LibraryTarget, LibraryTarget]:
    """A film and a book, each with history; the book with a file and a blocked release."""

    movie, book = host._seed_dune_pair(app, root)
    runtime = _runtime(app)
    for target, title in ((movie, "Dune.2021.1080p.BluRay-A"), (book, "Dune.m4b")):
        runtime.acquisitions.grab(
            target,
            (_item(app, target),),
            Release(title, f"http://feed.invalid/{target.owner}", protocol="torrent"),
            "feed",
        )
    return movie, book


def _listings(client: TestClient, root: Path) -> dict[str, object]:
    def read(path: str, **params: str) -> object:
        response = client.get(path, headers=HEADERS, params=params)
        assert response.status_code == 200, (path, response.text)
        return response.json()

    window = {"start": "2007-01-01", "end": "2007-01-31"}
    resolved = client.post(
        "/api/v1/resolve-path",
        headers=HEADERS,
        json={"input": f"{root}/Frank Herbert/Dune {{Scott Brick}}/Dune.m4b"},
    )
    assert resolved.status_code == 200, resolved.text
    search = cast(dict[str, object], read("/api/v1/metadata/search", query="dune"))
    return {
        "library": read("/api/v1/library"),
        "library-query": read("/api/v1/library", query="dune"),
        "library-cutoff": read("/api/v1/library", cutoff_unmet="true"),
        "library-kind": read("/api/v1/library", kind="audiobook"),
        "wanted": read("/api/v1/wanted"),
        "wanted-titles": read("/api/v1/wanted-titles"),
        "cutoff-unmet": read("/api/v1/cutoff-unmet"),
        "calendar": read("/api/v1/calendar", **window),
        "overview": read("/api/v1/overview"),
        "history": read("/api/v1/history"),
        "acquisition-history": read("/api/v1/acquisition-history"),
        "activity": cast(dict[str, object], read("/api/v1/activity"))["events"],
        "blocklist": read("/api/v1/blocklist"),
        "item-files": read("/api/v1/item-files"),
        "naming": read("/api/v1/naming"),
        "resolve": resolved.json()["claims"],
        "search": {name: search[name] for name in ("candidates", "unavailable", "searched")},
    }


def _film_rows(listings: dict[str, object], book: LibraryTarget) -> dict[str, list[object]]:
    """The history, activity and transition rows that are not about ``book``."""

    history = cast(dict[str, list[dict[str, object]]], listings["history"])["items"]
    activity = cast(list[dict[str, object]], listings["activity"])
    theirs = {row["acquisition"] for row in history if book.key in json.dumps(row)}
    return {
        name: [
            row
            for row in rows
            if book.key not in json.dumps(row) and row["acquisition"] not in theirs
        ]
        for name, rows in (
            ("history", history),
            ("activity", activity),
            (
                "acquisition-history",
                cast(list[dict[str, object]], listings["acquisition-history"]),
            ),
        )
    }


def _add_file(database: Path, target: LibraryTarget, item: str, path: str) -> None:
    from solarr.files.records import ItemFile
    from solarr.storage.database import create_library_engine
    from solarr.storage.files import ItemFileStore

    engine = create_library_engine(database)
    try:
        ItemFileStore(engine).record(ItemFile(None, target, item, path, "m4b-standard"))
    finally:
        engine.dispose()


def test_a_kind_that_is_off_is_listed_nowhere(tmp_path: Path) -> None:
    host._reset_recordings()
    host._METADATA_SEARCH_RESULTS = (
        MetadataCandidate(
            MetadataKind.AUDIOBOOK, MetadataIdentifier("audible", "com:B002V1OF70"), "Dune"
        ),
    )
    database = tmp_path / "library.db"
    root = tmp_path / "library"
    host._configure_providers(database, with_metadata=True)
    enable_audiobooks(database)
    app = _app(database)
    with TestClient(app) as client:
        _movie, book = _record(app, root)
        runtime = _runtime(app)
        entry = next(e for e in runtime.acquisitions.list() if e.target == book)
        client.post(
            "/api/v1/blocklist", headers=HEADERS, json={"acquisitions": [entry.id]}
        ).raise_for_status()
        _add_file(
            database, book, _item(app, book), f"{root}/Frank Herbert/Dune {{Scott Brick}}/Dune.m4b"
        )
        shown = _listings(client, root)
        queue = client.get("/api/v1/queue", headers=HEADERS).json()

        _switch(client, False)
        hidden = _listings(client, root)

        silent = []
        for name, value in hidden.items():
            text = json.dumps(value)
            assert book.key not in text, name
            assert '"audiobook' not in text, name
            if '"audiobook' not in json.dumps(shown[name]) and book.key not in json.dumps(
                shown[name]
            ):
                silent.append(name)
        # Only the calendar dates no audiobook, and a transition names no title; every
        # other listing showed this one.
        assert silent == ["calendar", "acquisition-history"]
        # Films answer the same rows as before, not merely fewer.
        films = _film_rows(shown, book)
        assert _film_rows(hidden, book) == films
        assert all(films.values())
        overview = cast(dict[str, object], hidden["overview"])
        assert (overview["targets"], overview["downloading"]) == (1, 1)
        # A download already sent is still listed, and its title still opens.
        assert client.get("/api/v1/queue", headers=HEADERS).json() == queue
        detail = client.get(f"/api/v1/library/{book.owner}/{book.key}", headers=HEADERS)
        assert detail.status_code == 200, detail.text
        assert client.get(
            "/api/v1/blocklist", headers=HEADERS, params={"target": f"{book.owner}/{book.key}"}
        ).json()

        _switch(client, True)
        assert _listings(client, root) == shown
        _switch(client, False)

    # The offline command reads the same switch.
    offline = _on_database(
        argparse.Namespace(
            kind="resolve-path",
            release=f"{root}/Frank Herbert/Dune {{Scott Brick}}/Dune.m4b",
            target=[],
        ),
        "resolve-path",
        database,
    )
    assert book.key not in json.dumps(offline)


def test_a_kind_that_is_off_is_neither_searched_nor_refreshed(tmp_path: Path) -> None:
    host._reset_recordings()
    host._METADATA_CATALOG[("audible", "com:B002V1OF70")] = host._dune_audiobook()
    database = tmp_path / "library.db"
    host._configure_providers(database, with_metadata=True)
    enable_audiobooks(database)
    app = _app(database)
    with TestClient(app) as client:
        movie, book = host._seed_dune_pair(app, tmp_path / "library")
        runtime = _runtime(app)
        _switch(client, False)
        spec = f"{book.owner}/{book.key}"

        assert "1 of 1 due item" in runtime.search_sweep.run()
        assert {record.target for record in runtime.upgrades.run()} <= {movie}
        host._FEED_RELEASES = (
            Release(
                "Frank Herbert - Dune m4b",
                "http://feed.invalid/book",
                protocol="torrent",
                categories=(3030,),
            ),
        )
        runtime.rss_sync.run()
        assert [request.categories for request in host._FEED_REQUESTS] == [(2000, 5000)]
        assert all(3030 not in query.categories for query in host._SEARCH_QUERIES)
        assert "audiobook" not in json.dumps(
            runtime.catalog_refresh.refresh_many(None), default=str
        )
        assert all(record.target != book for record in runtime.acquisitions.list())
        refreshed = runtime.target_metadata.get(book)
        assert refreshed is not None and refreshed.refreshed == host.NOW

        items = [_item(app, book)]
        body = {"target": spec, "items": items}
        refusals = [
            client.post("/api/v1/acquisitions", headers=HEADERS, json=body),
            client.post("/api/v1/search-operations", headers=HEADERS, json=body),
            client.get(
                "/api/v1/releases",
                headers=HEADERS,
                params={"target": spec, "items": items},
            ),
            client.post("/api/v1/upgrades", headers=HEADERS, params={"target": spec}),
            client.post(f"/api/v1/library/{spec}/refresh", headers=HEADERS),
            client.get(
                "/api/v1/metadata/search",
                headers=HEADERS,
                params={"query": "dune", "kind": "audiobook"},
            ),
            client.post(
                "/api/v1/library",
                headers=HEADERS,
                json={
                    "kind": "audiobook",
                    "namespace": "audible",
                    "id": "com:B002V1OF70",
                    "root_folder": str(tmp_path / "library"),
                    "profile": "audio-std",
                },
            ),
        ]
        for response in refusals:
            assert response.status_code == 409, (response.request.url, response.text)
            assert response.json()["detail"] == {"code": "media_kind_disabled", "message": OFF}


def test_a_search_queued_before_its_kind_was_switched_off_ends_refused(tmp_path: Path) -> None:
    host._reset_recordings()
    database = tmp_path / "library.db"
    host._configure_providers(database)
    enable_audiobooks(database)
    app = _app(database)
    with TestClient(app) as client:
        _movie, book = host._seed_dune_pair(app, tmp_path / "library")
        runtime = _runtime(app)
        held: list[Callable[[], object]] = []
        jobs = runtime.search_operations._jobs
        schedule = jobs.schedule_stored
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(
                jobs,
                "schedule_stored",
                lambda job_id, run, **kw: held.append(lambda: schedule(job_id, run, **kw)),
            )
            queued = runtime.search_operations.submit(book, (_item(app, book),))
        _switch(client, False)
        held[0]()
        jobs.poll(queued.job_id, timeout=10)

        operation = runtime.search_operations.get(queued.id)
        assert operation.message == OFF
        assert operation.outcome.value == "failed"
        assert not host._SEARCH_QUERIES


def test_a_required_kind_cannot_be_switched_off(tmp_path: Path) -> None:
    with TestClient(_app(tmp_path / "library.db")) as client:
        required = client.put("/api/v1/media-kinds/movie", headers=HEADERS, json={"enabled": False})
        assert required.status_code == 409, required.text
        assert required.json()["detail"]["code"] == "media_kind_required"
        unknown = client.put("/api/v1/media-kinds/podcast", headers=HEADERS, json={"enabled": True})
        assert unknown.status_code == 404, unknown.text


def test_switching_needs_settings_manage(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    with TestClient(_app(database)) as client:
        client.post(
            "/api/v1/users",
            headers=HEADERS,
            json={"username": "admin", "password": "correct horse battery", "role": "admin"},
        ).raise_for_status()
        client.post(
            "/api/v1/users",
            headers=HEADERS,
            json={"username": "member", "password": "correct horse battery", "role": "viewer"},
        ).raise_for_status()
        client.cookies.clear()
        client.post(
            "/api/v1/session",
            json={"username": "member", "password": "correct horse battery"},
        ).raise_for_status()
        refused = client.put(
            "/api/v1/media-kinds/audiobook",
            headers={"Origin": "http://testserver"},
            json={"enabled": True},
        )
        assert refused.status_code == 403, refused.text
    assert _setting(database) is None


def _audible_sources(client: TestClient) -> list[str]:
    rows = client.get("/api/v1/metadata-providers", headers=HEADERS).raise_for_status().json()
    return [row["key"] for row in rows if row["plugin_id"] == "org.solarr.audible"]


@pytest.mark.usefixtures("shared_tmdb_token")
def test_switching_on_adds_the_default_source_once(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    with TestClient(create_app(database, "api-secret")) as client:
        assert _audible_sources(client) == []
        _switch(client, True)
        assert _audible_sources(client) == ["audible"]
        client.delete("/api/v1/metadata-providers/audible", headers=HEADERS).raise_for_status()
        _switch(client, False)
        _switch(client, True)
        assert _audible_sources(client) == []


@pytest.mark.usefixtures("shared_tmdb_token")
def test_switching_on_beside_a_source_adds_none(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        client.post(
            "/api/v1/metadata-providers",
            headers=HEADERS,
            json={
                "key": "mine",
                "name": "Mine",
                "plugin_id": "org.solarr.audible",
                "configuration": {},
            },
        ).raise_for_status()
        _switch(client, True)
        assert _audible_sources(client) == ["mine"]


def test_switching_on_succeeds_where_the_default_source_cannot_be_added(tmp_path: Path) -> None:
    # This host has no Audible plugin at all.
    with TestClient(_app(tmp_path / "library.db")) as client:
        _switch(client, True)


def _audiobook_profiles(client: TestClient) -> list[tuple[str, str]]:
    rows = client.get("/api/v1/quality-profiles", headers=HEADERS).raise_for_status().json()
    return [(row["key"], row["name"]) for row in rows if row["domain"] == "audiobook"]


STORED = [("default-audiobook", "Any Audiobook")]


def _add_dune(client: TestClient, root: Path, profile: str) -> Response:
    host._METADATA_CATALOG[("audible", "com:B00US00001")] = host._dune_audiobook(
        "com", "B00US00001"
    )
    root.mkdir(exist_ok=True)
    client.post("/api/v1/root-folders", headers=HEADERS, json={"path": str(root)})
    return client.post(
        "/api/v1/library",
        headers=HEADERS,
        json={
            "kind": "audiobook",
            "namespace": "audible",
            "id": "com:B00US00001",
            "root_folder": str(root),
            "profile": profile,
        },
    )


def test_a_book_is_added_with_the_editable_profile_switching_on_stored(tmp_path: Path) -> None:
    host._reset_recordings()
    database = tmp_path / "library.db"
    host._configure_providers(database, with_metadata=True)
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM host_settings WHERE setting_key = ?", (ENABLED_KEY,))
    with TestClient(_app(database)) as client:
        assert _audiobook_profiles(client) == []
        _switch(client, True)
        assert _audiobook_profiles(client) == STORED

        added = _add_dune(client, tmp_path / "library", "default-audiobook")
        assert added.status_code == 201, added.text

        edited = client.put(
            "/api/v1/quality-profiles/default-audiobook",
            headers=HEADERS,
            json={"name": "Lossless", "groups": [["flac"]]},
        )
        assert edited.status_code == 200, edited.text
        # Switching again leaves an edited profile as it is.
        _switch(client, False)
        _switch(client, True)
        assert _audiobook_profiles(client) == [("default-audiobook", "Lossless")]


def test_switching_on_beside_an_audiobook_profile_stores_none(tmp_path: Path) -> None:
    with TestClient(_app(tmp_path / "library.db")) as client:
        client.post(
            "/api/v1/quality-profiles",
            headers=HEADERS,
            json={"key": "mine", "name": "Mine", "domain": "audiobook", "groups": [["flac"]]},
        ).raise_for_status()
        _switch(client, True)
        assert _audiobook_profiles(client) == [("mine", "Mine")]


def test_a_removed_audiobook_profile_returns_with_the_next_switch_and_no_restart(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    with TestClient(_app(database)) as client:
        _switch(client, True)
        client.delete(
            "/api/v1/quality-profiles/default-audiobook", headers=HEADERS
        ).raise_for_status()
    with TestClient(_app(database)) as client:
        assert _audiobook_profiles(client) == []
        _switch(client, False)
        _switch(client, True)
        assert _audiobook_profiles(client) == STORED


@pytest.mark.parametrize("on", [True, False])
def test_a_host_that_had_audiobooks_on_without_a_profile_gets_one_at_its_next_start(
    tmp_path: Path, on: bool
) -> None:
    database = tmp_path / "library.db"
    # As v0.9.0 left it: the setting alone.
    enable_audiobooks(database) if on else migrate(database)
    with TestClient(_app(database)) as client:
        assert _audiobook_profiles(client) == (STORED if on else [])


def test_a_start_leaves_a_host_with_its_own_profile_alone_also_once_that_is_removed(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    with TestClient(_app(database)) as client:
        client.post(
            "/api/v1/quality-profiles",
            headers=HEADERS,
            json={"key": "mine", "name": "Mine", "domain": "audiobook", "groups": [["flac"]]},
        ).raise_for_status()
    enable_audiobooks(database)
    with TestClient(_app(database)) as client:
        assert _audiobook_profiles(client) == [("mine", "Mine")]
        client.delete("/api/v1/quality-profiles/mine", headers=HEADERS).raise_for_status()
    with TestClient(_app(database)) as client:
        assert _audiobook_profiles(client) == []


def test_switching_on_succeeds_where_the_profile_cannot_be_stored(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    # Refused by the service today; an old database may hold it.
    QualityProfileStore(engine).add(replace(DEFAULT_PROFILE, key="default-audiobook"))
    engine.dispose()
    with TestClient(_app(database)) as client:
        _switch(client, True)
        assert _audiobook_profiles(client) == []


def test_an_add_with_a_profile_it_cannot_use_names_those_it_can(tmp_path: Path) -> None:
    host._reset_recordings()
    database = tmp_path / "library.db"
    host._configure_providers(database, with_metadata=True)
    with TestClient(_app(database)) as client:
        client.post(
            "/api/v1/quality-profiles",
            headers=HEADERS,
            json={"key": "web", "name": "Web", "groups": [["webdl-1080p"]]},
        ).raise_for_status()
        _switch(client, True)

        unknown = _add_dune(client, tmp_path / "library", "nope")
        assert unknown.status_code == 404, unknown.text
        assert unknown.json()["detail"] == (
            "unknown quality profile: 'nope'; audiobook quality profiles: 'default-audiobook'"
        )
        video = _add_dune(client, tmp_path / "library", "web")
        assert video.status_code == 422, video.text
        assert "audiobook quality profiles: 'default-audiobook'" in video.json()["detail"]
        book = _add_dune(client, tmp_path / "library", "default-audiobook").json()["target"]
        bulk = client.post(
            "/api/v1/library/bulk-edit",
            headers=HEADERS,
            json={"targets": [book], "profile": "web"},
        )
        assert bulk.status_code == 422, bulk.text
        assert "audiobook quality profiles: 'default-audiobook'" in bulk.json()["detail"]
        client.delete(f"/api/v1/library/{book}", headers=HEADERS).raise_for_status()

        client.delete(
            "/api/v1/quality-profiles/default-audiobook", headers=HEADERS
        ).raise_for_status()
        none = _add_dune(client, tmp_path / "library", "nope")
        assert none.status_code == 404, none.text
        assert "there is no audiobook quality profile, so add one first" in none.json()["detail"]


def test_films_and_series_answer_the_same_beside_a_kind_that_is_off(tmp_path: Path) -> None:
    host._reset_recordings()
    database = tmp_path / "library.db"
    enable_audiobooks(database)
    app = _app(database)
    with TestClient(app) as client:
        _record(app, tmp_path / "library")

        def bodies() -> list[object]:
            answers: list[object] = []
            for path in (
                "/api/v1/movies",
                "/api/v1/series",
                "/api/v1/library?kind=movie",
                "/api/v1/wanted?kind=movie",
                "/radarr/api/v3/movie",
                "/radarr/api/v3/queue",
                "/radarr/api/v3/history",
                "/radarr/api/v3/blocklist",
                "/sonarr/api/v3/series",
                "/sonarr/api/v3/queue",
            ):
                response = client.get(path, headers=HEADERS)
                assert response.status_code == 200, (path, response.text)
                answers.append(response.json())
            return answers

        on = bodies()
        _switch(client, False)
        assert bodies() == on


def test_a_manual_import_refuses_only_the_kind_that_is_off(tmp_path: Path) -> None:
    host._reset_recordings()
    database = tmp_path / "library.db"
    root = tmp_path / "library"
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "Dune.2021.1080p.BluRay.mkv").write_bytes(b"film")
    (incoming / "Dune.m4b").write_bytes(b"book")
    enable_audiobooks(database)
    app = _app(database)
    with TestClient(app) as client:
        movie, book = host._seed_dune_pair(app, root)
        requests = [
            {
                "path": path,
                "target": f"{target.owner}/{target.key}",
                "item_keys": [_item(app, target)],
            }
            for path, target in (("Dune.2021.1080p.BluRay.mkv", movie), ("Dune.m4b", book))
        ]
        _switch(client, False)

        scanned = client.get(
            "/api/v1/manual-import", headers=HEADERS, params={"folder": str(incoming)}
        ).raise_for_status()
        assert book.key not in scanned.text
        previewed = client.post(
            "/api/v1/manual-import/preview",
            headers=HEADERS,
            json={"folder": str(incoming), "files": requests},
        ).raise_for_status()

        film, audio = previewed.json()
        assert film["status"] == "ready", film
        assert (audio["status"], audio["reason"]) == ("blocked", OFF), audio
        committed = client.post(
            "/api/v1/manual-import",
            headers=HEADERS,
            json={"folder": str(incoming), "files": requests},
        ).raise_for_status()
        film_result, audio_result = committed.json()["results"]
        assert film_result["status"] == "imported", film_result
        assert (audio_result["status"], audio_result["message"]) == ("failed", OFF), audio_result
        files = client.get("/api/v1/item-files", headers=HEADERS).json()
        assert [row["target"].split("/")[0] for row in files] == ["movie"]


def test_the_audiobook_field_of_an_indexer_names_its_kind(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        plugins = client.get("/api/v1/plugins", headers=HEADERS).raise_for_status().json()
    named = {
        (plugin["plugin_id"], name): field["media_kind"]
        for plugin in plugins
        for name, field in plugin["configuration_schema"]["properties"].items()
        if "media_kind" in field
    }
    assert named == {
        ("org.solarr.newznab", "audiobook_categories"): "audiobook",
        ("org.solarr.torznab", "audiobook_categories"): "audiobook",
    }


def test_grab_and_retry_are_refused_for_a_kind_that_is_off(tmp_path: Path) -> None:
    host._reset_recordings()
    host._SEARCH_RELEASES = (
        Release("Frank Herbert - Dune m4b", "http://feed.invalid/book", protocol="torrent"),
    )
    database = tmp_path / "library.db"
    host._configure_providers(database)
    enable_audiobooks(database)
    app = _app(database)
    with TestClient(app) as client:
        _movie, book = host._seed_dune_pair(app, tmp_path / "library")
        runtime = _runtime(app)
        items = (_item(app, book),)
        record = runtime.acquisitions.grab(
            book,
            items,
            Release("Dune.m4b", "http://feed.invalid/held", protocol="torrent"),
            "feed",
        )
        found = client.get(
            "/api/v1/releases",
            headers=HEADERS,
            params={"target": f"{book.owner}/{book.key}", "items": list(items)},
        ).raise_for_status()
        candidate = found.json()[0]["id"]
        _switch(client, False)
        grabbed = len(host._GRABBED)

        with pytest.raises(MediaKindDisabled, match=OFF):
            runtime.acquisitions.grab(
                book,
                items,
                Release("Dune.m4b", "http://feed.invalid/other", protocol="torrent"),
                "feed",
            )
        with pytest.raises(MediaKindDisabled, match=OFF):
            runtime.acquisitions.retry(record.id)
        refused = client.post(
            "/api/v1/releases/grab", headers=HEADERS, json={"candidate": candidate}
        )
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"] == {"code": "media_kind_disabled", "message": OFF}
        assert len(host._GRABBED) == grabbed


def _with_instance(database: Path, plugin: str) -> None:
    migrate(database)
    engine = create_library_engine(database)
    try:
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND).add(
            PluginInstance(None, "gone", "Gone", plugin, 1, {})
        )
    finally:
        engine.dispose()


def test_an_instance_whose_plugin_is_gone_does_not_stand_in_for_the_source(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    _with_instance(database, "example.uninstalled")
    with TestClient(create_app(database, "api-secret")) as client:
        _switch(client, True)
        assert _audible_sources(client) == ["audible"]


def test_switching_announces_the_reads_that_depend_on_kinds(tmp_path: Path) -> None:
    app = _app(tmp_path / "library.db")
    with TestClient(app) as client:
        runtime = _runtime(app)
        seen: list[bool] = []
        runtime.events.subscribe(
            MediaKindSwitched,
            lambda event: seen.append(runtime.media_types.enabled(event.owner)),
        )
        _switch(client, True)
        _switch(client, False)
        # Published once the switch holds, so whoever reads again reads the new answer.
        assert seen == [True, False]


def test_a_finished_removal_of_a_kind_that_is_off_is_not_listed(tmp_path: Path) -> None:
    host._reset_recordings()
    database = tmp_path / "library.db"
    enable_audiobooks(database)
    app = _app(database)
    with TestClient(app) as client:
        movie, book = host._seed_dune_pair(app, tmp_path / "library")
        runtime = _runtime(app)
        for target in (book, movie):
            client.post(
                "/api/v1/library-removals",
                headers=HEADERS,
                json={"targets": [f"{target.owner}/{target.key}"]},
            ).raise_for_status()
        deadline = time.monotonic() + 10
        while any(removal.ended is None for removal in runtime.library_removals.list()):
            assert time.monotonic() < deadline
            time.sleep(0.01)
        shown = client.get("/api/v1/library-removals", headers=HEADERS).json()
        assert len(shown) == 2
        _switch(client, False)
        (left,) = client.get("/api/v1/library-removals", headers=HEADERS).json()
        assert left == shown[1]
        # Addressed by its id it still answers, and on again it is listed again.
        client.get(f"/api/v1/library-removals/{shown[0]['id']}", headers=HEADERS).raise_for_status()
        _switch(client, True)
        assert client.get("/api/v1/library-removals", headers=HEADERS).json() == shown


def test_a_running_removal_of_a_kind_that_is_off_stays_listed() -> None:
    target = LibraryTarget("audiobook", "book")
    title = RemovalTitle(target, "Dune", RemovalTitleState.PENDING)
    running = LibraryRemoval("1", NOW, False, (title,))
    finished = LibraryRemoval("2", NOW, False, (title,), ended=NOW)
    mixed = LibraryRemoval(
        "3", NOW, False, (title, replace(title, target=LibraryTarget("movie", "film"))), ended=NOW
    )

    shown = listed_removals((running, finished, mixed), frozenset({"audiobook"}))

    assert [removal.id for removal in shown] == ["1", "3"]
    assert shown[0] == running
    assert [item.target.owner for item in shown[1].titles] == ["movie"]


def test_the_offline_commands_and_the_host_agree_on_the_optional_kinds(tmp_path: Path) -> None:
    app = _app(tmp_path / "library.db")
    with TestClient(app):
        kinds = _runtime(app).media_types
        assert tuple(owner for owner in kinds.owners if kinds.optional(owner)) == OPTIONAL_OWNERS
