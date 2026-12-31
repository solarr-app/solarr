"""Stored title requests: what was asked for, and by whom (issue #106)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError

from solarr.accounts.service import AccountService, RequestAllowance
from solarr.acquisition.upgrades import ItemFileService
from solarr.host import WriteCoordinator
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.library.target_removal import TargetRemovalService
from solarr.library.writes import LibraryWriteService
from solarr.media import LibraryTarget
from solarr.policy.profiles import QualityProfileService
from solarr.quality.definitions import DEFAULT_PROFILE, VIDEO_DOMAIN, QualityCatalog
from solarr.storage.accounts import AccountStore
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.quality import QualityProfileStore
from solarr.storage.requests import NewRequest, RequestStore
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
)

from .conftest import downgrade_to

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


@dataclass
class Host:
    engine: Engine
    requests: RequestStore
    library: LibraryStore
    writes: LibraryWriteService
    removals: TargetRemovalService
    accounts: AccountService
    user: int


@pytest.fixture
def host(tmp_path: Path) -> Iterator[Host]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    RootFolderStore(engine).add(RootFolder(None, "/media"))
    QualityProfileStore(engine).add(DEFAULT_PROFILE)
    writes = WriteCoordinator()
    library = LibraryStore(engine=engine)
    removals = TargetRemovalService(
        QualityProfileService(
            QualityCatalog.default().registry(VIDEO_DOMAIN), QualityProfileStore(engine), writes
        ),
        ItemFileService(ItemFileStore(engine), writes),
        LibraryDetailService(TargetDetailStore(engine), ItemMonitoringStore(engine), writes),
        RootFolderService(RootFolderStore(engine), writes),
        writes,
        {"movie": library.remove_movie, "tv": library.remove_tv},
    )
    accounts = AccountService(AccountStore(engine), writes)
    accounts.create("admin", "correct horse", "admin")
    user = accounts.create("ada", "correct horse", "requester").id
    yield Host(
        engine,
        RequestStore(engine),
        library,
        LibraryWriteService(engine, writes),
        removals,
        accounts,
        user,
    )
    engine.dispose()


def _movie(title: str = "A Film") -> MetadataResult:
    return MetadataResult(MetadataKind.MOVIE, title, (MetadataIdentifier("tmdb", "78"),), year=1982)


def _series(title: str = "A Show") -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES,
        title,
        (MetadataIdentifier("tvdb", "123"),),
        year=2024,
        episodes=(EpisodeMetadata(MetadataIdentifier("tvdb", "1001"), 1, 1, "Pilot"),),
    )


def _add(host: Host, result: MetadataResult) -> LibraryTarget:
    series = result.kind is MetadataKind.SERIES
    add = host.writes.add_series if series else host.writes.add_movie
    return add(
        result,
        owner="tv" if series else "movie",
        provider_instance_key="source",
        refreshed=NOW,
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path=f"/media/{result.title}",
    ).target


def _request(user: int, target: LibraryTarget | None, **changes: object) -> NewRequest:
    request = NewRequest(
        user_id=user,
        target=target,
        kind="movie",
        identifiers=(MetadataIdentifier("tmdb", "78"), MetadataIdentifier("imdb", "tt0083658")),
        title="A Film",
        year=1982,
        part=None,
        part_label=None,
        requested_at=NOW,
    )
    return replace(request, **changes)


def test_requests_read_back_newest_first_with_who_asked(host: Host) -> None:
    other = host.accounts.create("grace", "correct horse", "requester").id

    first, season = host.requests.record(
        (
            _request(host.user, LibraryTarget("movie", "film")),
            _request(
                host.user,
                LibraryTarget("tv", "show"),
                kind="series",
                year=None,
                part="season-1",
                part_label="Season 1",
                requested_at=NOW + timedelta(hours=1),
            ),
        )
    )
    (theirs,) = host.requests.record((_request(other, LibraryTarget("movie", "film")),))

    assert host.requests.anything_to_show()
    assert host.requests.of_user(host.user) == (season, first)
    assert first.target == LibraryTarget("movie", "film")
    assert first.identifiers[0] == MetadataIdentifier("tmdb", "78")
    assert (first.part, season.part, season.year) == (None, "season-1", None)
    assert first.requested_at == NOW
    assert host.requests.everyone() == ((season, "ada"), (theirs, "grace"), (first, "ada"))


def test_requests_are_counted_per_person_and_media_type(host: Host) -> None:
    host.requests.record(
        (
            _request(host.user, LibraryTarget("movie", "old"), requested_at=NOW - timedelta(8)),
            _request(host.user, LibraryTarget("movie", "edge"), requested_at=NOW - timedelta(7)),
            _request(host.user, None),
            _request(host.user, LibraryTarget("tv", "show"), kind="series"),
        )
    )

    assert host.requests.counted_since(host.user, "movie", NOW - timedelta(7)) == 2
    assert host.requests.counted_since(host.user, "series", NOW - timedelta(7)) == 1
    assert host.requests.counted_since(host.user + 1, "movie", NOW - timedelta(7)) == 0


def test_allowances_are_set_one_media_type_at_a_time(host: Host) -> None:
    host.requests.set_allowances(
        host.user,
        (RequestAllowance("movie", True, 5), RequestAllowance("series", True, 3)),
    )
    host.requests.set_allowances(host.user, (RequestAllowance("movie", False, None),))

    assert host.requests.allowances(host.user) == (
        RequestAllowance("movie", False, None),
        RequestAllowance("series", True, 3),
    )


@pytest.mark.parametrize("result", [_movie(), _series()], ids=["movie", "series"])
def test_request_survives_a_metadata_refresh(host: Host, result: MetadataResult) -> None:
    target = _add(host, result)
    host.requests.record((_request(host.user, target),))
    renamed = replace(result, title="Renamed")
    series = result.kind is MetadataKind.SERIES
    refresh = host.writes.refresh_series if series else host.writes.refresh_movie
    rows = "SELECT id FROM library_targets"
    with closing(sqlite3.connect(str(host.engine.url.database))) as connection:
        connection.execute("INSERT INTO library_targets (owner, target_key) VALUES ('x', 'x')")
        connection.commit()
        before = connection.execute(rows).fetchall()

    outcome = refresh(target, lambda *_args: ("source", renamed), NOW)

    assert outcome.title == "Renamed"
    with closing(sqlite3.connect(str(host.engine.url.database))) as connection:
        # The refresh really did delete and reinsert the title's row.
        assert connection.execute(rows).fetchall() != before
    (held,) = host.requests.of_user(host.user)
    assert held.target == target


@pytest.mark.parametrize("result", [_movie(), _series()], ids=["movie", "series"])
def test_removing_the_title_unlinks_its_requests_for_good(
    host: Host, result: MetadataResult
) -> None:
    target = _add(host, result)
    host.requests.record((_request(host.user, target),))

    assert host.removals.remove_owned(target).removed

    (held,) = host.requests.of_user(host.user)
    assert held.target is None
    assert held.title == "A Film"
    assert _add(host, result) == target
    assert host.requests.of_user(host.user) == (held,)


def test_a_removal_that_rolls_back_leaves_the_request_linked(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = _add(host, _movie())
    host.requests.record((_request(host.user, target),))

    def fail(*_args: object) -> None:
        raise RuntimeError("after the row was removed")

    monkeypatch.setattr(LibraryDetailService, "forget_target", fail)
    with pytest.raises(RuntimeError, match="after the row"):
        host.removals.remove_owned(target)

    (held,) = host.requests.of_user(host.user)
    assert held.target == target


def test_removing_the_account_removes_its_requests(host: Host) -> None:
    host.requests.record((_request(host.user, LibraryTarget("movie", "film")),))
    host.requests.set_allowances(host.user, (RequestAllowance("movie", True, 5),))

    host.accounts.remove(host.user)

    assert not host.requests.anything_to_show()
    assert host.requests.allowances(host.user) == ()


def test_one_row_per_person_title_and_part(host: Host) -> None:
    target = _add(host, _movie())
    host.requests.record((_request(host.user, target),))

    with pytest.raises(IntegrityError):
        host.requests.record((_request(host.user, target),))
    with pytest.raises(IntegrityError):
        # One refused row stores none of its batch.
        host.requests.record((_request(host.user, target, part="2"), _request(host.user, target)))
    assert len(host.requests.of_user(host.user)) == 1

    host.removals.remove_owned(target)
    host.requests.record((_request(host.user, None),))
    host.requests.record((_request(host.user, _add(host, _movie())),))

    assert len(host.requests.of_user(host.user)) == 3


def test_migration_0069_runs_twice(tmp_path: Path, real_migrations: None) -> None:
    del real_migrations
    database = tmp_path / "library.db"
    migrate(database)
    downgrade_to(database, "0068_missing_since")
    migrate(database)
    # An upgrade interrupted after the tables, before the revision was recorded.
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("DROP INDEX ix_requests_counted")
        connection.execute("UPDATE alembic_version SET version_num = '0068_missing_since'")

    migrate(database)

    with closing(sqlite3.connect(database)) as connection:
        held = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE tbl_name IN ('requests', 'request_allowances')"
            )
        }
    assert {"requests", "request_allowances", "ix_requests_title", "ix_requests_counted"} <= held


def test_cancelling_soft_deletes_without_refunding_weekly_limit(host: Host) -> None:
    target = _add(host, _movie())
    other_user = host.accounts.create("sam", "correct horse", "requester").id
    (first,) = host.requests.record((_request(host.user, target),))

    # Wrong user_id cannot cancel another user's request.
    assert host.requests.cancel(first.id, cancelled_at=NOW, user_id=other_user) is None
    assert len(host.requests.of_user(host.user)) == 1

    cancelled = host.requests.cancel(first.id, cancelled_at=NOW, user_id=host.user)
    assert cancelled is not None and cancelled.id == first.id
    # Idempotent: cancelling again finds no active row.
    assert host.requests.cancel(first.id, cancelled_at=NOW, user_id=host.user) is None
    assert host.requests.of_user(host.user) == ()
    assert host.requests.everyone() == ()
    # Weekly limit still counts the soft-deleted row.
    assert host.requests.counted_since(host.user, "movie", NOW - timedelta(days=7)) == 1

    # Re-requesting the same title/part is allowed after cancellation.
    (again,) = host.requests.record(
        (_request(host.user, target, requested_at=NOW + timedelta(minutes=1)),)
    )
    assert again.id != first.id
    assert len(host.requests.of_user(host.user)) == 1
    assert host.requests.counted_since(host.user, "movie", NOW - timedelta(days=7)) == 2


def test_deleted_account_does_not_recycle_request_ids(host: Host) -> None:
    target = _add(host, _movie())
    temp_user = host.accounts.create("temp", "correct horse", "requester").id
    (first,) = host.requests.record((_request(temp_user, target),))
    host.accounts.remove(temp_user)

    (second,) = host.requests.record((_request(host.user, target),))
    assert second.id > first.id


def test_migration_0070_downgrades_cleanly_after_re_request_and_runs_twice(
    tmp_path: Path, real_migrations: None
) -> None:
    del real_migrations
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    writes = WriteCoordinator()
    accounts = AccountService(AccountStore(engine), writes)
    accounts.create("admin", "correct horse", "admin")
    user = accounts.create("ada", "correct horse", "requester").id
    store = RequestStore(engine)
    target = LibraryTarget("movie", "film")
    (first,) = store.record((_request(user, target),))
    assert store.cancel(first.id, cancelled_at=NOW, user_id=user) is not None
    store.record((_request(user, target, requested_at=NOW + timedelta(minutes=1)),))
    engine.dispose()

    # Downgrade succeeds even when cancelled and active rows shared the same target/part,
    # and preserves both rows for weekly-limit history.
    downgrade_to(database, "0069_requests")
    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute("SELECT owner, target_key FROM requests ORDER BY id").fetchall()
    assert rows == [(None, None), ("movie", "film")]

    # Re-upgrading and running twice after an interrupted upgrade succeeds.
    migrate(database)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("UPDATE alembic_version SET version_num = '0069_requests'")
    migrate(database)
