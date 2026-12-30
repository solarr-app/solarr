from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, NoReturn

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlalchemy.exc import IntegrityError

import solarr.storage.database
from solarr.api.app import create_app
from solarr.media import LibraryTarget, MediaItem, MovieEdition, MovieRecord
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr.storage.tags import CompatibilityTagStore, TagReferencedError, TagStore
from solarr_plugin_api import INDEXER_KIND

from .held_reads import warm_held_reads

HEADERS = {"X-Api-Key": "api-secret"}
MOVIE: dict[str, Any] = {
    "key": "blade-runner",
    "title": "Blade Runner",
    "year": 1982,
    "editions": [{"key": "default", "aliases": [], "is_default": True}],
}
SERIES: dict[str, Any] = {
    "key": "babylon-5",
    "title": "Babylon 5",
    "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
}


def _migrate_to(database: Path, revision: str) -> None:
    config = Config()
    config.set_main_option(
        "script_location", str(Path(solarr.storage.database.__file__).with_name("migrations"))
    )
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database.resolve()}")
    command.upgrade(config, revision)


def test_legacy_compatibility_tags_migrate_one_for_one(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    _migrate_to(database, "0019_notifier_events")
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO compat_tags (surface, remote_id, label) VALUES (?, ?, ?)",
            (
                ("sonarr", 1, "request"),
                ("radarr", 1, "request"),
                ("sonarr", 2, "REQUEST"),
                ("radarr", 2, "   "),
            ),
        )
        connection.commit()

    migrate(database)

    with sqlite3.connect(database) as connection:
        native = connection.execute("SELECT id, label FROM native_tags ORDER BY id").fetchall()
        projected = connection.execute(
            "SELECT surface, remote_id, label, tag_id, retired FROM compat_tags ORDER BY id"
        ).fetchall()
        assignments = connection.execute("SELECT * FROM target_tag_assignments").fetchall()
    assert [row[1] for row in native] == ["request", "request", "REQUEST", "   "]
    assert [(row[0], row[1], row[2]) for row in projected] == [
        ("sonarr", 1, "request"),
        ("radarr", 1, "request"),
        ("sonarr", 2, "REQUEST"),
        ("radarr", 2, "   "),
    ]
    assert len({row[3] for row in projected}) == 4
    assert all(row[4] == 0 for row in projected)
    assert assignments == []


def test_native_tag_lifecycle_assignments_filtering_and_nonreuse(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        assert client.post("/api/v1/movies", headers=HEADERS, json=MOVIE).status_code == 200
        assert client.post("/api/v1/series", headers=HEADERS, json=SERIES).status_code == 200
        kids = client.post("/api/v1/tags", headers=HEADERS, json={"label": "  Kids\u00a0 TV  "})
        drama = client.post("/api/v1/tags", headers=HEADERS, json={"label": "Drama"})
        duplicate = client.post("/api/v1/tags", headers=HEADERS, json={"label": "kids tv"})
        assert kids.status_code == 201
        assert kids.json()["label"] == "Kids TV"
        assert duplicate.status_code == 409
        kids_id, drama_id = kids.json()["id"], drama.json()["id"]

        assigned = client.put(
            "/api/v1/library/movie/blade-runner/tags",
            headers=HEADERS,
            json={"tag_ids": [kids_id]},
        )
        assert assigned.json()["tag_ids"] == [kids_id]
        kids_remote = next(
            tag["id"]
            for tag in client.get("/radarr/api/v3/tag", headers=HEADERS).json()
            if tag["label"] == "Kids TV"
        )
        stay = client.post("/radarr/api/v3/tag", headers=HEADERS, json={"label": "Stay"}).json()
        invalid_assignment = client.put(
            "/api/v1/library/movie/blade-runner/tags",
            headers=HEADERS,
            json={"tag_ids": [kids_id, 999999]},
        )
        assert invalid_assignment.status_code == 404
        assert client.get("/api/v1/library/movie/blade-runner/tags", headers=HEADERS).json()[
            "tag_ids"
        ] == [kids_id]
        assert (
            client.put(
                "/api/v1/library/tv/babylon-5/tags",
                headers=HEADERS,
                json={"tag_ids": [drama_id]},
            ).status_code
            == 200
        )
        filtered = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params=[("tag_id", kids_id), ("tag_id", drama_id), ("page_size", 1)],
        ).json()
        assert filtered["total"] == 2
        assert len(filtered["items"]) == 1
        assert (
            client.get("/api/v1/library", headers=HEADERS, params={"tag_id": 999999}).status_code
            == 404
        )
        refused = client.delete(f"/api/v1/tags/{kids_id}", headers=HEADERS)
        assert refused.status_code == 422
        assert refused.json()["detail"]["titles"] == 1
        assert (
            client.put(
                "/api/v1/library/movie/blade-runner/tags",
                headers=HEADERS,
                json={"tag_ids": []},
            ).status_code
            == 200
        )
        assert client.delete(f"/api/v1/tags/{kids_id}", headers=HEADERS).status_code == 200
        replacement = client.post(
            "/api/v1/tags", headers=HEADERS, json={"label": "Replacement"}
        ).json()
        assert replacement["id"] > kids_id
        compat_replacement = client.post(
            "/radarr/api/v3/tag", headers=HEADERS, json={"label": "Compat replacement"}
        ).json()
        remaining = client.get("/radarr/api/v3/tag", headers=HEADERS).json()
        assert kids_remote not in {tag["id"] for tag in remaining}
        assert compat_replacement["id"] > kids_remote
        assert any(tag == stay for tag in remaining)

    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as restarted:
        detail = restarted.get("/api/v1/library/tv/babylon-5", headers=HEADERS).json()
        assert detail["tag_ids"] == [drama_id]


@pytest.mark.parametrize(
    ("surface", "native_path", "compat_path", "target_path"),
    (
        ("radarr", "/api/v1/movies", "/radarr/api/v3/movie/1", "movie/blade-runner"),
        ("sonarr", "/api/v1/series", "/sonarr/api/v3/series/1", "tv/babylon-5"),
    ),
)
def test_compatibility_assignments_round_trip_known_and_unknown_ids(
    tmp_path: Path, surface: str, native_path: str, compat_path: str, target_path: str
) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        document = MOVIE if surface == "radarr" else SERIES
        assert client.post(native_path, headers=HEADERS, json=document).status_code == 200
        native_only = client.post(
            "/api/v1/tags", headers=HEADERS, json={"label": "native only"}
        ).json()
        created = client.post(
            f"/{surface}/api/v3/tag", headers=HEADERS, json={"label": "request"}
        ).json()
        known = created["id"]
        updated = client.put(
            compat_path,
            headers=HEADERS,
            json={"monitored": True, "tags": [known, 999999]},
        )
        # Upstream's `[RestPutById]` answers `Accepted`: every PUT recorded in
        # tests/fixtures/compat_scope/tag_assignments/ is a 202.
        assert updated.status_code == 202
        assert updated.json()["tags"] == [known, 999999]
        native_request = next(
            tag
            for tag in client.get("/api/v1/tags", headers=HEADERS).json()
            if tag["label"] == "request"
        )
        assert native_request["id"] != known
        assert native_only["id"] != native_request["id"]
        assert client.get(f"/api/v1/library/{target_path}", headers=HEADERS).json()["tag_ids"] == [
            native_request["id"]
        ]
        cleared = client.put(compat_path, headers=HEADERS, json={"monitored": True})
        assert cleared.status_code == 202
        assert cleared.json()["tags"] == []


def test_a_tag_in_use_is_refused_with_what_uses_it_counted(tmp_path: Path) -> None:
    """The refusal gives the counts as numbers, so the UI can say them."""

    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        assert client.post("/api/v1/movies", headers=HEADERS, json=MOVIE).status_code == 200
        assert client.post("/api/v1/series", headers=HEADERS, json=SERIES).status_code == 200
        tag = client.post("/api/v1/tags", headers=HEADERS, json={"label": "Kids"}).json()["id"]
        for path in ("movie/blade-runner", "tv/babylon-5"):
            assigned = client.put(
                f"/api/v1/library/{path}/tags", headers=HEADERS, json={"tag_ids": [tag]}
            )
            assert assigned.status_code == 200, assigned.text
        indexer = client.post(
            "/api/v1/indexers",
            headers=HEADERS,
            json={
                "name": "Scoped",
                "plugin_id": "org.solarr.torznab",
                "configuration": {
                    "url": "http://127.0.0.1:1",
                    "api_key": "secret",
                    "timeout": "0.01",
                },
                "tag_ids": [tag],
            },
        )
        assert indexer.status_code == 200, indexer.text

        refused = client.delete(f"/api/v1/tags/{tag}", headers=HEADERS)

    assert refused.status_code == 422
    assert refused.json()["detail"] == {
        "code": "tag_referenced",
        "titles": 2,
        "indexers": 1,
        "message": "this tag is on 2 titles and 1 indexer",
    }


def test_indexer_scope_references_block_tag_deletion(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    tags = TagStore(engine)
    tag = tags.add("Private")
    indexers = PluginInstanceStore(engine, kind=INDEXER_KIND)
    indexers.add(
        PluginInstance(None, "scoped", "Scoped", "example.indexer", 1, {}, tag_ids=(tag.id,))
    )

    try:
        tags.remove(tag.id)
    except TagReferencedError as error:
        assert error.references.indexers == 1
    else:
        raise AssertionError("scoped tag deletion was allowed")

    try:
        indexers.replace(
            PluginInstance(None, "scoped", "Scoped", "example.indexer", 1, {}, tag_ids=(999999,))
        )
    except LookupError:
        pass
    else:
        raise AssertionError("unknown scope tag was accepted")
    assert indexers.get("scoped").tag_ids == (tag.id,)

    indexers.remove("scoped")
    tags.remove(tag.id)
    assert tags.list() == ()


def test_projection_collision_uses_alias_without_merging(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    library = LibraryStore(engine=engine)
    target = LibraryTarget("movie", "one")
    library.add_movie(
        MovieRecord(
            target,
            "One",
            (),
            2001,
            (MovieEdition(MediaItem(target, "default"), is_default=True),),
        )
    )
    compat = CompatibilityTagStore(engine)
    legacy = compat.add("sonarr", "request")
    other = compat.add("radarr", "request")
    TagStore(engine).replace(target, (legacy.tag_id,))

    radarr = compat.list("radarr")
    assert len(radarr) == 2
    assert {row.tag_id for row in radarr} == {legacy.tag_id, other.tag_id}
    assert {row.label for row in radarr} == {"request", f"request [solarr-{legacy.tag_id}]"}


def test_target_replacement_preserves_assignments_and_removal_drops_them(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    library = LibraryStore(engine=engine)
    tags = TagStore(engine)
    target = LibraryTarget("movie", "one")

    def record(title: str) -> MovieRecord:
        return MovieRecord(
            target,
            title,
            (),
            2001,
            (MovieEdition(MediaItem(target, "default"), is_default=True),),
        )

    library.add_movie(record("One"))
    tag = tags.add("Keep")
    tags.replace(target, (tag.id,))
    library.replace_movie(record("One renamed"))
    assert tags.tag_ids(target) == (tag.id,)
    library.remove_movie(target)
    assert tags.tag_ids(target) == ()
    tags.remove(tag.id)


def test_tag_filter_composes_before_paging_at_fixed_read_cost(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    statements: list[str] = []

    def record_statement(*args: Any) -> None:
        # The listener is process-wide: count only this host's database.
        if args[0].engine.url.database == str(database):
            statements.append(str(args[2]))

    with TestClient(app) as client:
        # Count these reads only, without unrelated watchdog expiry queries.
        app.state.runtime.search_operations.shutdown()
        tag_id = client.post("/api/v1/tags", headers=HEADERS, json={"label": "Keep"}).json()["id"]
        for index in range(5):
            key = f"movie-{index}"
            assert (
                client.post(
                    "/api/v1/movies",
                    headers=HEADERS,
                    json={**MOVIE, "key": key, "title": f"Keep {index}"},
                ).status_code
                == 200
            )
            if index % 2 == 0:
                assert (
                    client.put(
                        f"/api/v1/library/movie/{key}/tags",
                        headers=HEADERS,
                        json={"tag_ids": [tag_id]},
                    ).status_code
                    == 200
                )
        warm_held_reads(app.state.runtime)
        event.listen(Engine, "before_cursor_execute", record_statement)
        try:
            small = client.get(
                "/api/v1/library",
                headers=HEADERS,
                params={"tag_id": tag_id, "query": "keep", "kind": "movie", "page_size": 1},
            )
            small_cost = len(statements)
            statements.clear()
        finally:
            event.remove(Engine, "before_cursor_execute", record_statement)
        for index in range(5, 25):
            key = f"movie-{index}"
            assert (
                client.post(
                    "/api/v1/movies",
                    headers=HEADERS,
                    json={**MOVIE, "key": key, "title": f"Keep {index}"},
                ).status_code
                == 200
            )
            if index % 2 == 0:
                assert (
                    client.put(
                        f"/api/v1/library/movie/{key}/tags",
                        headers=HEADERS,
                        json={"tag_ids": [tag_id]},
                    ).status_code
                    == 200
                )
        warm_held_reads(app.state.runtime)
        event.listen(Engine, "before_cursor_execute", record_statement)
        try:
            large = client.get(
                "/api/v1/library",
                headers=HEADERS,
                params={"tag_id": tag_id, "query": "keep", "kind": "movie", "page_size": 1},
            )
            large_cost = len(statements)
        finally:
            event.remove(Engine, "before_cursor_execute", record_statement)

    assert small.json()["total"] == 3
    assert large.json()["total"] == 13
    assert len(small.json()["items"]) == len(large.json()["items"]) == 1
    assert small_cost == large_cost
    assert small_cost > 0


@pytest.mark.parametrize(
    ("cause", "status", "message"),
    [
        (sqlite3.IntegrityError("UNIQUE constraint failed: compat_tags.label"), 409, "Conflict"),
        (sqlite3.OperationalError("disk I/O error"), 500, "Internal Server Error"),
    ],
)
def test_a_compat_write_a_constraint_refuses_is_a_conflict_as_upstream_answers_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cause: sqlite3.Error,
    status: int,
    message: str,
) -> None:
    """Both emulated error pipelines answer 409 for a SQLite constraint
    failure on a POST or PUT, and 500 for any other database error."""

    def refused(self: object, surface: str, label: str) -> NoReturn:
        raise IntegrityError("INSERT INTO compat_tags ...", {}, cause)

    monkeypatch.setattr(CompatibilityTagStore, "add", refused)
    with TestClient(
        create_app(tmp_path / "library.db", "api-secret"), raise_server_exceptions=False
    ) as client:
        answer = client.post("/sonarr/api/v3/tag", headers=HEADERS, json={"label": "anime"})

    assert answer.status_code == status, answer.text
    # The cause's SQL and values stay out of the answer.
    assert answer.json() == {"message": message}
    assert answer.headers["cache-control"] == "no-cache,no-store"


def test_a_compat_tag_rename_renames_the_native_tag_everywhere(tmp_path: Path) -> None:
    """Upstream's ``PUT tag/{id}`` renames; the tag keeps its id."""

    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        anime = client.post("/sonarr/api/v3/tag", headers=HEADERS, json={"label": "anime"})
        client.post("/sonarr/api/v3/tag", headers=HEADERS, json={"label": "kids"})
        remote_id = anime.json()["id"]

        renamed = client.put(
            f"/sonarr/api/v3/tag/{remote_id}",
            headers=HEADERS,
            json={"id": remote_id, "label": "cartoons"},
        )
        taken = client.put(
            f"/sonarr/api/v3/tag/{remote_id}", headers=HEADERS, json={"label": "Kids"}
        )
        unknown = client.put("/sonarr/api/v3/tag/99", headers=HEADERS, json={"label": "x"})
        compat = client.get("/sonarr/api/v3/tag", headers=HEADERS).json()
        native = client.get("/api/v1/tags", headers=HEADERS).json()

    assert renamed.status_code == 202, renamed.text
    assert renamed.json() == {"label": "cartoons", "id": remote_id}
    assert renamed.headers["location"] == f"/api/v3/tag/{remote_id}"
    # Native labels are unique ignoring case, so another tag's is refused.
    assert taken.status_code == 400, taken.text
    assert taken.json()[0]["propertyName"] == "label"
    assert unknown.status_code == 404
    assert unknown.content == b""
    assert [(row["id"], row["label"]) for row in compat] == [(remote_id, "cartoons"), (2, "kids")]
    assert sorted(row["label"] for row in native) == ["cartoons", "kids"]
