"""The Library field catalog and whole-library sorts (walkthrough R06).

Every field the host offers as a sort orders the whole library before paging,
so these read one row per page: an order that only rearranged a page would
answer page by page in title order and fail here.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine

from solarr.accounts.preferences import LIBRARY_FIELD_IDS
from solarr.api.app import create_app
from solarr.files.records import ItemFile
from solarr.media import AudiobookEdition, AudiobookRecord, LibraryTarget, MediaItem
from solarr.quality.definitions import AUDIOBOOK_DOMAIN, QualityGroup, QualityProfile
from solarr.storage.metadata import StoredTargetMetadata
from solarr_parser import Revision
from solarr_plugin_api import MetadataIdentifier, MetadataKind, MetadataRating, MetadataResult

from .held_reads import warm_held_reads

HEADERS = {"X-Api-Key": "api-secret"}

ALIEN = LibraryTarget("movie", "alien")
BLADE = LibraryTarget("movie", "blade-runner")
BABYLON = LibraryTarget("tv", "babylon-5")
COLUMBO = LibraryTarget("tv", "columbo")

#: Short names for the four titles, in title order.
A, BAB, BLA, C = "Alien", "Babylon 5", "Blade Runner", "Columbo"


def _seed(client: TestClient, runtime: Any) -> None:
    def post(path: str, body: dict[str, Any]) -> None:
        assert client.post(path, headers=HEADERS, json=body).status_code == 200

    post(
        "/api/v1/series",
        {
            "key": "columbo",
            "title": "Columbo",
            "details": {"monitored": False, "added": "2026-01-04T00:00:00Z"},
            "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
        },
    )
    post(
        "/api/v1/movies",
        {
            "key": "blade-runner",
            "title": "Blade Runner",
            "year": 1982,
            "details": {"added": "2026-01-01T00:00:00Z"},
            "editions": [{"key": "default", "aliases": [], "is_default": True}],
        },
    )
    post(
        "/api/v1/series",
        {
            "key": "babylon-5",
            "title": "Babylon 5",
            "details": {"path": "/tv/Babylon 5", "added": "2026-01-03T00:00:00Z"},
            "episodes": [
                {"key": "s01e01", "season": 1, "number": 1, "air_date": "1994-01-26"},
                {"key": "s01e02", "season": 1, "number": 2, "air_date": "2999-01-01"},
                # Earlier, but unmonitored: not the next airing.
                {
                    "key": "s01e03",
                    "season": 1,
                    "number": 3,
                    "air_date": "2998-01-01",
                    "monitored": False,
                },
                {"key": "s01e04", "season": 1, "number": 4, "air_date": "1994-02-02"},
                # Later, but unmonitored: not the previous airing.
                {
                    "key": "s01e05",
                    "season": 1,
                    "number": 5,
                    "air_date": "1995-01-01",
                    "monitored": False,
                },
            ],
        },
    )
    post(
        "/api/v1/movies",
        {
            "key": "alien",
            "title": "Alien",
            "year": 1979,
            "details": {"path": "/movies/Alien (1979)", "added": "2026-01-02T00:00:00Z"},
            "editions": [
                {"key": "default", "aliases": [], "is_default": True},
                {"key": "directors-cut", "aliases": ["Director's Cut"], "is_default": False},
            ],
        },
    )
    groups = (QualityGroup(("hdtv-720p",)), QualityGroup(("bluray-1080p",)))
    runtime.profiles.add(QualityProfile(None, "locked", "Locked", groups))
    runtime.profiles.add(QualityProfile(None, "zeta", "Zeta", groups))
    runtime.profiles.assign(ALIEN, "locked")
    runtime.profiles.assign(BABYLON, "zeta")
    for target, item, size in ((ALIEN, "default", 5_000_000_000), (BABYLON, "s01e01", 10**9)):
        runtime.item_files.record(
            ItemFile(None, target, item, f"/{target.key}/{item}.mkv", "hdtv-720p", Revision(), size)
        )
    for target, result in (
        (
            ALIEN,
            MetadataResult(
                kind=MetadataKind.MOVIE,
                title="Alien",
                identifiers=(MetadataIdentifier("tmdb", "348"),),
                status="Released",
                studio="Brandywine",
                physical_release=date(1980, 1, 1),
                ratings=(MetadataRating("tmdb", 8.5, 100),),
            ),
        ),
        (
            BABYLON,
            MetadataResult(
                kind=MetadataKind.SERIES,
                title="Babylon 5",
                identifiers=(MetadataIdentifier("tvmaze", "1"),),
                status="Ended",
                network="PTEN",
                studio="Not the network",
                # TVmaze states no votes: its value alone is the rating.
                ratings=(MetadataRating("tvmaze", 9.0),),
            ),
        ),
        (
            BLADE,
            MetadataResult(
                kind=MetadataKind.MOVIE,
                title="Blade Runner",
                identifiers=(MetadataIdentifier("tmdb", "78"),),
                digital_release=date(2998, 6, 1),
            ),
        ),
        (
            COLUMBO,
            MetadataResult(
                kind=MetadataKind.SERIES,
                title="Columbo",
                identifiers=(MetadataIdentifier("tvmaze", "2"),),
                # Nobody has rated it: a zero from zero votes is no rating.
                ratings=(MetadataRating("tvmaze", 0.0, 0),),
            ),
        ),
    ):
        runtime.target_metadata.record(
            StoredTargetMetadata(target, result, "tmdb-main", datetime(2026, 8, 25, tzinfo=UTC))
        )


#: Each sortable field's whole-library order, ascending then descending,
#: written out by hand. Unknown values sort last in both directions, and rows
#: a field cannot tell apart keep title order.
ORDERS: dict[str, tuple[list[str], list[str]]] = {
    "title": ([A, BAB, BLA, C], [C, BLA, BAB, A]),
    "year": ([A, BLA, BAB, C], [BLA, A, BAB, C]),
    "kind": ([A, BLA, BAB, C], [BAB, C, A, BLA]),
    "items": ([BLA, C, A, BAB], [BAB, A, BLA, C]),
    "files": ([BLA, C, A, BAB], [A, BAB, BLA, C]),
    # Babylon 5 lacks one episode: the one dated 2999 is not missing yet.
    "missing": ([C, A, BAB, BLA], [A, BAB, BLA, C]),
    "monitored": ([C, A, BAB, BLA], [A, BAB, BLA, C]),
    "size": ([BLA, C, BAB, A], [A, BAB, BLA, C]),
    "profile": ([BLA, C, A, BAB], [BAB, A, BLA, C]),
    "status": ([BAB, A, BLA, C], [A, BAB, BLA, C]),
    "network": ([A, BAB, BLA, C], [BAB, A, BLA, C]),
    "release": ([BLA, BAB, A, C], [BAB, BLA, A, C]),
    "aired": ([A, BAB, BLA, C], [BAB, A, BLA, C]),
    "rating": ([A, BAB, BLA, C], [BAB, A, BLA, C]),
    "path": ([A, BAB, BLA, C], [BAB, A, BLA, C]),
    "added": ([BLA, A, BAB, C], [C, BAB, A, BLA]),
    "author": ([A, BAB, BLA, C], [A, BAB, BLA, C]),
    "narrator": ([A, BAB, BLA, C], [A, BAB, BLA, C]),
    "runtime": ([A, BAB, BLA, C], [A, BAB, BLA, C]),
}


def _titles(client: TestClient, sort: str, descending: bool) -> list[str]:
    titles: list[str] = []
    for page in range(1, 5):
        answer = client.get(
            "/api/v1/library",
            headers=HEADERS,
            params={"sort": sort, "descending": descending, "page": page, "page_size": 1},
        )
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert (body["total"], body["pages"]) == (4, 4)
        titles += [row["title"] for row in body["items"]]
    return titles


@pytest.fixture
def seeded(tmp_path: Path) -> Any:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        _seed(client, app.state.runtime)
        yield client


def test_the_catalog_names_every_field_and_what_the_host_can_do_with_it(seeded: Any) -> None:
    answer = seeded.get("/api/v1/library/fields", headers=HEADERS)

    assert answer.status_code == 200
    fields = {field["id"]: field for field in answer.json()}
    assert list(fields) == list(ORDERS)
    assert all(field["sortable"] for field in fields.values())
    assert {key for key, field in fields.items() if field["filterable"]} == {
        "kind",
        "missing",
        "monitored",
    }
    assert fields["size"]["format"] == "bytes"
    assert fields["release"]["format"] == "date"
    assert fields["aired"]["format"] == "date"
    assert fields["size"]["descending_first"] is True
    assert fields["title"]["descending_first"] is False
    # What is next reads soonest first; what came out last, latest first.
    assert fields["release"]["descending_first"] is False
    assert fields["aired"]["descending_first"] is True
    # Saved view options name every field but the title, which is always drawn.
    assert list(LIBRARY_FIELD_IDS) == [key for key in fields if key != "title"]


def test_every_sortable_field_orders_the_whole_library_across_pages(
    seeded: TestClient, subtests: pytest.Subtests
) -> None:
    for field, (ascending, descending) in ORDERS.items():
        with subtests.test(field=field):
            assert _titles(seeded, field, False) == ascending
            assert _titles(seeded, field, True) == descending


@pytest.mark.parametrize(
    ("field", "expected"),
    [("missing", [A, BAB, BLA, C]), ("added", [C, BAB, A, BLA]), ("title", [A, BAB, BLA, C])],
)
def test_a_sort_without_a_direction_takes_the_fields_first_direction(
    seeded: Any, field: str, expected: list[str]
) -> None:
    # A link or script written before the catalog asked `sort=missing` alone
    # for the most missing first; it still gets that.
    answer = seeded.get("/api/v1/library", headers=HEADERS, params={"sort": field})

    assert answer.status_code == 200
    assert [row["title"] for row in answer.json()["items"]] == expected


def test_a_file_shared_by_several_items_counts_once_on_disk(seeded: Any) -> None:
    runtime = seeded.app.state.runtime
    # A multi-episode file: one row per episode, one file on disk.
    runtime.item_files.record(
        ItemFile(None, BABYLON, "s01e04", "/babylon-5/s01e01.mkv", "hdtv-720p", Revision(), 10**9)
    )

    rows = {
        row["title"]: row for row in seeded.get("/api/v1/library", headers=HEADERS).json()["items"]
    }

    assert rows[BAB]["file_count"] == 2
    assert rows[BAB]["size_on_disk"] == 10**9


def test_an_unknown_sort_is_refused_rather_than_ignored(seeded: Any) -> None:
    answer = seeded.get("/api/v1/library", headers=HEADERS, params={"sort": "colour"})

    assert answer.status_code == 422
    assert "colour" in answer.json()["detail"]


def test_each_row_carries_every_catalog_value(seeded: Any) -> None:
    rows = {
        row["title"]: row for row in seeded.get("/api/v1/library", headers=HEADERS).json()["items"]
    }

    def values(title: str) -> tuple[object, ...]:
        row = rows[title]
        return (
            row["size_on_disk"],
            row["quality_profile"],
            row["status"],
            row["network"],
            row["release"],
            row["last_aired"],
            row["rating"],
        )

    # A movie states its studio and its release, ahead or passed; a series its
    # network and its next and previous monitored airings (the unmonitored
    # episodes either side are skipped).
    assert values(A) == (
        5_000_000_000,
        "Locked",
        "Released",
        "Brandywine",
        None,
        "1980-01-01",
        8.5,
    )
    assert values(BAB) == (10**9, "Zeta", "Ended", "PTEN", "2999-01-01", "1994-02-02", 9.0)
    assert values(BLA) == (0, "Any", None, None, "2998-06-01", None, None)
    assert values(C) == (0, "Any", None, None, None, None, None)
    assert rows[A]["details"]["path"] == "/movies/Alien (1979)"


@pytest.mark.parametrize("sort", ["title", "size", "profile", "release", "aired", "rating"])
def test_a_sorted_page_costs_the_same_reads_whatever_the_library_holds(
    tmp_path: Path, sort: str
) -> None:
    database = tmp_path / "library.db"
    app = create_app(database, "api-secret")
    statements: list[str] = []

    def record(*args: Any) -> None:
        # The listener is process-wide: count only this host's database.
        if args[0].engine.url.database == str(database):
            statements.append(str(args[2]))

    def grow(client: TestClient, start: int, stop: int) -> None:
        for index in range(start, stop):
            target = LibraryTarget("movie", f"title-{index}")
            assert (
                client.post(
                    "/api/v1/movies",
                    headers=HEADERS,
                    json={
                        "key": target.key,
                        "title": f"Title {index}",
                        "editions": [{"key": "default", "aliases": [], "is_default": True}],
                    },
                ).status_code
                == 200
            )
            app.state.runtime.item_files.record(
                ItemFile(None, target, "default", f"/{index}.mkv", "hdtv-720p", Revision(), index)
            )
            app.state.runtime.target_metadata.record(
                StoredTargetMetadata(
                    target,
                    MetadataResult(
                        kind=MetadataKind.MOVIE,
                        title=target.key,
                        identifiers=(MetadataIdentifier("tmdb", target.key),),
                        studio="Studio",
                        ratings=(MetadataRating("tmdb", index / 10),),
                    ),
                    "tmdb-main",
                    datetime(2026, 8, 25, tzinfo=UTC),
                )
            )

    def cost(client: TestClient) -> int:
        warm_held_reads(app.state.runtime)
        statements.clear()
        event.listen(Engine, "before_cursor_execute", record)
        try:
            answer = client.get(
                "/api/v1/library", headers=HEADERS, params={"sort": sort, "page_size": 5}
            )
        finally:
            event.remove(Engine, "before_cursor_execute", record)
        assert answer.status_code == 200
        return len(statements)

    with TestClient(app) as client:
        app.state.runtime.search_operations.shutdown()
        grow(client, 0, 5)
        small = cost(client)
        grow(client, 5, 50)
        large = cost(client)

    assert large == small


def test_library_fields_catalog_includes_author_narrator_runtime_and_media_kinds(
    seeded: TestClient,
) -> None:
    answer = seeded.get("/api/v1/library/fields", headers=HEADERS)
    assert answer.status_code == 200
    fields = {row["id"]: row for row in answer.json()}
    assert fields["author"]["media_kinds"] == ["audiobook"]
    assert fields["author"]["sortable"] is True
    assert fields["narrator"]["media_kinds"] == ["audiobook"]
    assert fields["narrator"]["sortable"] is True
    assert fields["runtime"]["format"] == "duration"
    assert fields["runtime"]["sortable"] is True
    assert fields["runtime"]["media_kinds"] is None
    assert fields["network"]["media_kinds"] == ["movie", "series"]
    assert fields["aired"]["media_kinds"] == ["movie", "series"]
    assert fields["title"]["media_kinds"] is None


def test_library_rows_expose_and_sort_by_author_narrator_and_runtime_with_nulls_last(
    seeded: Any,
) -> None:
    enable = seeded.put("/api/v1/media-kinds/audiobook", headers=HEADERS, json={"enabled": True})
    assert enable.status_code == 200, enable.text

    runtime = seeded.app.state.runtime
    audio_profile = QualityProfile(
        None,
        "audio-upgrade",
        "Audio Upgrade",
        (QualityGroup(("mp3-standard",)), QualityGroup(("m4b-high",))),
        domain=AUDIOBOOK_DOMAIN,
    )
    runtime.profiles.add(audio_profile)

    books = [
        AudiobookRecord(
            target=LibraryTarget("audiobook", "book-a"),
            title="Alpha Book",
            aliases=(),
            year=2020,
            editions=(
                AudiobookEdition(
                    MediaItem(LibraryTarget("audiobook", "book-a"), "default"),
                    is_default=True,
                    runtime_minutes=900,
                ),
            ),
            author="Zed Author",
            narrator="Amy Reader",
        ),
        AudiobookRecord(
            target=LibraryTarget("audiobook", "book-b"),
            title="Beta Book",
            aliases=(),
            year=2021,
            editions=(
                AudiobookEdition(
                    MediaItem(LibraryTarget("audiobook", "book-b"), "default"),
                    is_default=True,
                    runtime_minutes=None,
                ),
            ),
            author="Ann Author",
            narrator="Ben Reader",
        ),
        AudiobookRecord(
            target=LibraryTarget("audiobook", "book-c"),
            title="Gamma Book",
            aliases=(),
            year=2022,
            editions=(
                AudiobookEdition(
                    MediaItem(LibraryTarget("audiobook", "book-c"), "default"),
                    is_default=True,
                    runtime_minutes=None,
                ),
            ),
            author="Mid Author",
            narrator="",
        ),
    ]
    for record in books:
        runtime.library.add_audiobook(record)
        runtime.profiles.assign(record.target, "audio-upgrade")
        runtime.item_files.record(
            ItemFile(
                None,
                record.target,
                "default",
                f"/books/{record.target.key}.mp3",
                "mp3-standard",
                Revision(),
                1000,
            )
        )

    # Beta Book gets runtime from metadata fallback; Alpha Book keeps edition runtime.
    runtime.target_metadata.record(
        StoredTargetMetadata(
            LibraryTarget("audiobook", "book-a"),
            MetadataResult(
                kind=MetadataKind.AUDIOBOOK,
                title="Alpha Book",
                identifiers=(MetadataIdentifier("audible", "com:B000000001"),),
                runtime_minutes=123,
            ),
            "audible-main",
            datetime(2026, 8, 25, tzinfo=UTC),
        )
    )
    runtime.target_metadata.record(
        StoredTargetMetadata(
            LibraryTarget("audiobook", "book-b"),
            MetadataResult(
                kind=MetadataKind.AUDIOBOOK,
                title="Beta Book",
                identifiers=(MetadataIdentifier("audible", "com:B000000002"),),
                runtime_minutes=450,
            ),
            "audible-main",
            datetime(2026, 8, 25, tzinfo=UTC),
        )
    )
    # Also attach metadata runtime to Alien (movie) and Babylon 5 (series).
    runtime.target_metadata.record(
        StoredTargetMetadata(
            ALIEN,
            MetadataResult(
                kind=MetadataKind.MOVIE,
                title="Alien",
                identifiers=(MetadataIdentifier("tmdb", "348"),),
                status="Released",
                studio="Brandywine",
                physical_release=date(1980, 1, 1),
                runtime_minutes=117,
                ratings=(MetadataRating("tmdb", 8.5, 100),),
            ),
            "tmdb-main",
            datetime(2026, 8, 25, tzinfo=UTC),
        )
    )
    runtime.target_metadata.record(
        StoredTargetMetadata(
            BABYLON,
            MetadataResult(
                kind=MetadataKind.SERIES,
                title="Babylon 5",
                identifiers=(MetadataIdentifier("tvmaze", "1"),),
                status="Ended",
                network="PTEN",
                runtime_minutes=44,
                ratings=(MetadataRating("tvmaze", 9.0),),
            ),
            "tmdb-main",
            datetime(2026, 8, 25, tzinfo=UTC),
        )
    )

    def fetch_rows(sort: str, descending: bool, *, cutoff_unmet: bool) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "kind": "audiobook",
            "sort": sort,
            "descending": descending,
        }
        if cutoff_unmet:
            params["cutoff_unmet"] = True
        response = seeded.get("/api/v1/library", headers=HEADERS, params=params)
        assert response.status_code == 200, response.text
        return list(response.json()["items"])

    for cutoff_unmet in (False, True):
        by_author = fetch_rows("author", False, cutoff_unmet=cutoff_unmet)
        assert [row["title"] for row in by_author] == ["Beta Book", "Gamma Book", "Alpha Book"]
        assert [(row["author"], row["narrator"], row["runtime_minutes"]) for row in by_author] == [
            ("Ann Author", "Ben Reader", 450),
            ("Mid Author", None, None),
            ("Zed Author", "Amy Reader", 900),
        ]

        by_narrator_asc = fetch_rows("narrator", False, cutoff_unmet=cutoff_unmet)
        assert [row["title"] for row in by_narrator_asc] == [
            "Alpha Book",
            "Beta Book",
            "Gamma Book",
        ]
        by_narrator_desc = fetch_rows("narrator", True, cutoff_unmet=cutoff_unmet)
        assert [row["title"] for row in by_narrator_desc] == [
            "Beta Book",
            "Alpha Book",
            "Gamma Book",
        ]

        by_runtime_desc = fetch_rows("runtime", True, cutoff_unmet=cutoff_unmet)
        assert [row["title"] for row in by_runtime_desc] == [
            "Alpha Book",
            "Beta Book",
            "Gamma Book",
        ]
        by_runtime_asc = fetch_rows("runtime", False, cutoff_unmet=cutoff_unmet)
        assert [row["title"] for row in by_runtime_asc] == [
            "Beta Book",
            "Alpha Book",
            "Gamma Book",
        ]

    # Movie and series rows also expose runtime_minutes from metadata (and null author/narrator).
    all_rows = {
        row["title"]: row for row in seeded.get("/api/v1/library", headers=HEADERS).json()["items"]
    }
    assert (
        all_rows[A]["author"],
        all_rows[A]["narrator"],
        all_rows[A]["runtime_minutes"],
    ) == (None, None, 117)
    assert (
        all_rows[BAB]["author"],
        all_rows[BAB]["narrator"],
        all_rows[BAB]["runtime_minutes"],
    ) == (None, None, 44)
    assert all_rows[BLA]["runtime_minutes"] is None


def test_media_kinds_expose_default_library_views(seeded: TestClient) -> None:
    response = seeded.get("/api/v1/media-kinds", headers=HEADERS)
    assert response.status_code == 200, response.text
    by_id = {row["id"]: row["default_library_views"] for row in response.json()}
    assert by_id["movie"] == {
        "table_columns": ["year", "items", "files", "missing", "monitored"],
        "list_facts": ["files", "missing"],
        "poster_facts": [],
    }
    assert by_id["tv"] == {
        "table_columns": ["year", "items", "files", "missing", "monitored"],
        "list_facts": ["files", "missing"],
        "poster_facts": [],
    }
    assert by_id["audiobook"] == {
        "table_columns": ["author", "narrator", "runtime", "year", "files", "monitored"],
        "list_facts": ["author", "narrator", "runtime", "files", "missing"],
        "poster_facts": ["author", "narrator", "runtime"],
    }


def test_migration_0072_adds_media_fact_columns_and_resets_summaries(tmp_path: Path) -> None:
    import sqlite3

    from alembic import command
    from alembic.config import Config

    import solarr.storage.database as db_mod

    database = tmp_path / "upgrade_0072.db"
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(db_mod.__file__).with_name("migrations")))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database.resolve()}")
    command.upgrade(cfg, "0071_external_user_auth")

    with sqlite3.connect(database) as conn:
        conn.execute(
            "INSERT INTO library_summaries ("
            "owner, target_key, target_key_sort, kind, kind_sort, title, sort_title, year, "
            "monitored, item_count, file_count, missing_count, size_bytes, has_remote_poster, "
            "status, status_sort, origin, origin_sort, release_date, aired_date, rating, "
            "summary_date, next_date_change"
            ") VALUES ("
            "'movie', 'stale', 'stale', 'movie', 'movie', 'Stale', 'stale', 2020, "
            "1, 1, 0, 1, 0, 0, '', NULL, '', NULL, NULL, NULL, NULL, '2026-01-01', NULL"
            ")"
        )
        conn.execute(
            "UPDATE library_summary_state SET revision = 5, max_summary_date = '2026-01-01' "
            "WHERE id = 1"
        )
        conn.commit()

    command.upgrade(cfg, "0072_library_summary_media_facts")

    with sqlite3.connect(database) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info('library_summaries')")}
        assert {"author", "author_sort", "narrator", "narrator_sort", "runtime_minutes"} <= cols
        assert conn.execute("SELECT COUNT(*) FROM library_summaries").fetchone()[0] == 0
        assert conn.execute(
            "SELECT id, revision, max_summary_date FROM library_summary_state"
        ).fetchall() == [(1, None, None)]

    command.downgrade(cfg, "0071_external_user_auth")

    with sqlite3.connect(database) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info('library_summaries')")}
        assert (
            cols & {"author", "author_sort", "narrator", "narrator_sort", "runtime_minutes"}
            == set()
        )
