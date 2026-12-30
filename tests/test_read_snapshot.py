"""Polled multi-statement readers see one committed state.

pysqlite emits ``BEGIN`` only before DML, so each SELECT of a read sees the
latest commit. Each case commits a write from another connection right after
the reader's first statement; the reader must return exactly what it returned
before that write, never its own first rows joined to the write's later ones.
The mid-read commit relies on WAL, which lets a writer commit while a reader's
snapshot is open.
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine, event, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from solarr.library.file_organization import ManagedLocation, OrganizationEntry
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TvRecord,
)
from solarr.policy.formats import CustomFormat, ReleaseTitleSpecification
from solarr.quality.definitions import QualityGroup, QualityProfile
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.file_organization import FileOrganizationStore
from solarr.storage.formats import CustomFormatStore
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr.storage.quality import QualityProfileStore
from solarr.storage.schema import HostSettingRow
from solarr.storage.snapshot import read_snapshot
from solarr.storage.tags import CompatibilityTagStore, TagStore
from solarr_parser import InterpretationShape
from solarr_plugin_api import INDEXER_KIND

Read = Callable[[], object]
Commit = Callable[[], object]


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    yield engine
    engine.dispose()


@contextmanager
def _commit_after_first_select(engine: Engine, commit: Commit) -> Generator[None]:
    armed = [True]

    def hook(
        _connection: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _many: object,
    ) -> None:
        if armed[0] and statement.startswith("SELECT"):
            armed[0] = False
            commit()

    event.listen(engine, "after_cursor_execute", hook)
    try:
        yield
    finally:
        event.remove(engine, "after_cursor_execute", hook)
    assert not armed[0], "the read issued no SELECT"


def _movie(title: str, alias: str, editions: tuple[str, ...]) -> MovieRecord:
    target = LibraryTarget("movie", "arrival")
    return MovieRecord(
        target,
        title,
        (alias,),
        2016,
        tuple(
            MovieEdition(MediaItem(target, key), (key.title(),), is_default=index == 0)
            for index, key in enumerate(editions)
        ),
    )


def _series(episodes: int) -> TvRecord:
    target = LibraryTarget("tv", "show")
    return TvRecord(
        target,
        f"Show {episodes}",
        (),
        tuple(
            EpisodeRecord(
                MediaItem(target, f"s01e{number:02}"),
                1,
                number,
                absolute_numbers=(number,),
                air_date=date(2024, 1, number),
            )
            for number in range(1, episodes + 1)
        ),
        InterpretationShape.SEASON_EPISODE,
    )


def _organization(engine: Engine, how: str) -> tuple[Read, Commit]:
    # ``interrupt`` turns the operation and its selected entries over in one
    # transaction; a split read gave a queued operation with failed entries.
    store = FileOrganizationStore(engine)
    target = LibraryTarget("movie", "arrival")
    created = store.create(
        target,
        ManagedLocation("/library/Arrival (2016)", "movies", "/library"),
        (
            OrganizationEntry(
                "entry",
                ("default",),
                ("Arrival",),
                "/library/arrival.mkv",
                "/library/Arrival (2016)/Arrival (2016).mkv",
                "ready",
                "",
            ),
        ),
    )
    operation, _ = store.accept(created.id, ("entry",))

    reads: dict[str, Read] = {
        "get": lambda: store.get(operation.id),
        "list_target": lambda: store.list_target(target, 5),
        "active": store.active,
    }
    return reads[how], lambda: store.interrupt(operation.id, "host stopped")


def _acquisition(engine: Engine, how: str) -> tuple[Read, Commit]:
    # ``update`` moves the state and rewrites the file and format lists together.
    store = AcquisitionStore(engine)
    target = LibraryTarget("movie", "arrival")
    grabbed = store.add(
        AcquisitionRecord(
            "",
            target,
            ("default",),
            AcquisitionState.GRABBED,
            "arrival",
            "grabbed",
            matched_formats=("x264",),
            files=("/downloads/arrival.mkv",),
        ),
        None,
    )
    imported = AcquisitionRecord(
        grabbed.id,
        target,
        ("default",),
        AcquisitionState.IMPORTED,
        "arrival",
        "imported",
        matched_formats=("x265", "hdr"),
        files=("/library/Arrival (2016)/Arrival (2016).mkv",),
    )
    reads: dict[str, Read] = {
        "get": lambda: store.get(grabbed.id),
        "list": lambda: store.list(target),
        "summaries": lambda: store.summaries(superseded=True),
        "records": lambda: store.records((grabbed.id,)),
    }
    return reads[how], lambda: store.update(imported)


def _movies(engine: Engine) -> tuple[Read, Commit]:
    store = LibraryStore(engine=engine)
    store.add_movie(_movie("Arrival", "Story of Your Life", ("theatrical",)))
    renamed = _movie("Arrival (2016)", "Heptapod", ("theatrical", "extended"))
    return lambda: store.movie_records("movie"), lambda: store.replace_movie(renamed)


def _shows(engine: Engine) -> tuple[Read, Commit]:
    store = LibraryStore(engine=engine)
    store.add_tv(_series(1))
    return lambda: store.tv_records("tv"), lambda: store.replace_tv(_series(2))


def _profile(groups: tuple[str, ...], score: int) -> QualityProfile:
    return QualityProfile(
        None,
        "web",
        f"Web {score}",
        tuple(QualityGroup((definition,)) for definition in groups),
        format_scores={"x265": score},
        cutoff=groups[-1],
    )


def _quality(engine: Engine, listed: bool) -> tuple[Read, Commit]:
    # ``replace`` rewrites the groups, their items and the scores with the row.
    store = QualityProfileStore(engine)
    store.add(_profile(("webdl-720p",), 10))
    edited = _profile(("webdl-1080p", "bluray-1080p"), 20)
    read: Read = store.list if listed else lambda: store.get("web")
    return read, lambda: store.replace(edited)


def _format(pattern: str) -> CustomFormat:
    return CustomFormat(None, "x265", pattern.upper(), (ReleaseTitleSpecification(pattern),))


def _formats(engine: Engine, listed: bool) -> tuple[Read, Commit]:
    store = CustomFormatStore(engine)
    store.add(_format("x265"))
    read: Read = store.list if listed else lambda: store.get("x265")
    return read, lambda: store.replace(_format("hevc"))


def _compat_tags(engine: Engine, by_target: bool) -> tuple[Read, Commit]:
    # Assignments move from a known tag to an unresolved remote id in one
    # transaction; a split read reported both.
    target = LibraryTarget("movie", "arrival")
    LibraryStore(engine=engine).add_movie(_movie("Arrival", "Story of Your Life", ("default",)))
    store = CompatibilityTagStore(engine)
    known = store.add("radarr", "request")
    store.replace_assignments("radarr", target, (known.remote_id,))

    def read() -> object:
        if by_target:
            return store.assigned_remote_ids_by_target("radarr")
        return store.assigned_remote_ids("radarr", target)

    return read, lambda: store.replace_assignments("radarr", target, (known.remote_id + 50,))


def _plugin(name: str, tag_id: int) -> PluginInstance:
    return PluginInstance(None, "tracker", name, "example.tracker", 1, {}, tag_ids=(tag_id,))


def _plugins(engine: Engine, listed: bool) -> tuple[Read, Commit]:
    # ``replace`` updates the instance and rewrites its tag scope together.
    tags = TagStore(engine)
    first, second = tags.add("first"), tags.add("second")
    store = PluginInstanceStore(engine, kind=INDEXER_KIND)
    store.add(_plugin("Tracker", first.id))
    read: Read = store.list if listed else lambda: store.get("tracker")
    return read, lambda: store.replace(_plugin("Tracker 2", second.id))


def _tag_references(engine: Engine) -> tuple[Read, Commit]:
    target = LibraryTarget("movie", "arrival")
    LibraryStore(engine=engine).add_movie(_movie("Arrival", "Story of Your Life", ("default",)))
    tags = TagStore(engine)
    tag = tags.add("request")
    return lambda: tags.references(tag.id), lambda: tags.replace(target, (tag.id,))


CASES: dict[str, Callable[[Engine], tuple[Read, Commit]]] = {
    "file_organization.get": lambda engine: _organization(engine, "get"),
    "file_organization.list_target": lambda engine: _organization(engine, "list_target"),
    "file_organization.active": lambda engine: _organization(engine, "active"),
    "acquisitions.get": lambda engine: _acquisition(engine, "get"),
    "acquisitions.list": lambda engine: _acquisition(engine, "list"),
    "acquisitions.summaries": lambda engine: _acquisition(engine, "summaries"),
    "acquisitions.records": lambda engine: _acquisition(engine, "records"),
    "library.movie_records": _movies,
    "library.tv_records": _shows,
    "quality_profiles.get": lambda engine: _quality(engine, listed=False),
    "quality_profiles.list": lambda engine: _quality(engine, listed=True),
    "custom_formats.get": lambda engine: _formats(engine, listed=False),
    "custom_formats.list": lambda engine: _formats(engine, listed=True),
    "compat_tags.assigned_remote_ids": lambda engine: _compat_tags(engine, by_target=False),
    "compat_tags.assigned_remote_ids_by_target": lambda engine: _compat_tags(
        engine, by_target=True
    ),
    "plugins.get": lambda engine: _plugins(engine, listed=False),
    "plugins.list": lambda engine: _plugins(engine, listed=True),
    "tags.references": _tag_references,
}


@pytest.mark.parametrize("case", CASES)
def test_a_commit_between_a_readers_statements_never_reaches_its_value(
    engine: Engine, case: str
) -> None:
    read, commit = CASES[case](engine)
    before = read()

    with _commit_after_first_select(engine, commit):
        observed = read()

    assert observed == before
    assert read() != before, "the mid-read commit changed nothing the reader returns"


def _setting(session: Session) -> str | None:
    return session.scalar(select(HostSettingRow.value).where(HostSettingRow.setting_key == "k"))


def _write_setting(engine: Engine, value: str) -> None:
    with Session(engine) as session, session.begin():
        session.merge(HostSettingRow(setting_key="k", value=value))


def test_a_snapshot_holds_its_first_read_and_refuses_writes(engine: Engine) -> None:
    """The helper reads one state, cannot write, and returns a clean connection.

    A write inside it must fail outright: a snapshot that writes after another
    writer committed would fail with ``SQLITE_BUSY_SNAPSHOT`` regardless of
    ``busy_timeout``, so the helper is never a read-then-write.
    """

    _write_setting(engine, "old")
    engine.dispose()  # one pooled connection from here: the helper's

    with read_snapshot(engine) as session:
        snapshot_connection = session.connection().connection.driver_connection
        assert _setting(session) == "old"
        _write_setting(engine, "new")
        assert _setting(session) == "old"
        with pytest.raises(OperationalError, match="readonly"):
            session.execute(text("UPDATE host_settings SET value = 'mine'"))
        with pytest.raises(OperationalError, match="readonly"):
            session.add(HostSettingRow(setting_key="other", value="mine"))
            session.flush()

    # The snapshot's connection and the writer's are both back in the pool.
    with engine.connect() as first, engine.connect() as second:
        pooled = (first, second)
        assert snapshot_connection in {pool.connection.driver_connection for pool in pooled}
        assert [pool.exec_driver_sql("PRAGMA query_only").scalar() for pool in pooled] == [0, 0]
    with Session(engine) as session:
        assert _setting(session) == "new"


def test_a_write_session_still_reads_then_writes_past_a_concurrent_commit(
    engine: Engine,
) -> None:
    """Ordinary sessions keep pysqlite's lazy write transaction.

    A write session that reads, sees another writer commit, then writes must
    succeed. An engine-wide ``BEGIN`` would pin its read to a snapshot and fail
    the write with ``SQLITE_BUSY_SNAPSHOT``; the read-only helper must also not
    leave its ``BEGIN`` or ``query_only`` on the pooled connection it returns.
    """

    _write_setting(engine, "old")
    engine.dispose()
    with read_snapshot(engine) as session:
        assert _setting(session) == "old"

    with Session(engine) as session, session.begin():
        assert _setting(session) == "old"
        _write_setting(engine, "concurrent")
        session.merge(HostSettingRow(setting_key="k", value=f"{_setting(session)}+mine"))

    with Session(engine) as session:
        assert _setting(session) == "concurrent+mine"


def test_a_snapshot_that_cannot_reset_discards_its_connection(engine: Engine) -> None:
    """A failed reset must not return a read-only connection to the pool."""

    failures = [RuntimeError("rollback failed")]

    def fail_once(_connection: object) -> None:
        if failures:
            raise failures.pop()

    event.listen(engine, "rollback", fail_once)
    try:
        with pytest.raises(RuntimeError, match="rollback failed"), read_snapshot(engine) as session:
            assert _setting(session) is None
    finally:
        event.remove(engine, "rollback", fail_once)

    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA query_only").scalar() == 0
    _write_setting(engine, "written")
    with Session(engine) as session:
        assert _setting(session) == "written"
