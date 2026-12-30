"""Repairing catalogs an unchecked refresh damaged."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from solarr.cli import main
from solarr.files.records import ItemFile
from solarr.library.catalog_repair import SeriesRepair, open_source_database, repair_catalogs
from solarr.library.writes import item_key_from_external_ids
from solarr.media import EpisodeRecord, LibraryTarget, MediaItem, SceneNumber, TvRecord
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import ItemMonitoring, ItemMonitoringStore
from solarr.storage.files import ItemFileStore
from solarr.storage.metadata import StoredTargetMetadata, TargetMetadataStore
from solarr.storage.schema import (
    AcquisitionHistoryRow,
    AcquisitionItemRow,
    AcquisitionRow,
    JobRow,
    ReleaseBlocklistRow,
    SearchOperationRow,
    SearchReservationRow,
    SearchSweepItemRow,
)
from solarr_parser import Revision
from solarr_plugin_api import EpisodeMetadata, MetadataIdentifier, MetadataKind, MetadataResult

NOW = datetime(2026, 10, 11, 12, tzinfo=UTC)
IMPORTED = LibraryTarget("tv", "one-piece")
NATIVE = LibraryTarget("tv", "native")
MIXED = LibraryTarget("tv", "mixed")


def _key(namespace: str, value: int) -> str:
    return item_key_from_external_ids((MetadataIdentifier(namespace, str(value)),))


# What a TVmaze refresh added beside the imported run, in its numbering: inside
# the held season 1, so not what the stored, agreeing listing adds.
FREE = _key("tvmaze", 1)  # nothing refers to it
FILED = _key("tvmaze", 2)  # has a file
GRABBED = _key("tvmaze", 3)  # a grabbed acquisition names it
BLOCKED = _key("tvmaze", 4)  # a blocklist entry names it
SWEPT = _key("tvmaze", 5)  # the sweep searched it: failed acquisition, finished search
RESERVED = _key("tvmaze", 6)  # a search in flight reserves it
QUEUED = _key("tvmaze", 10)  # a search in flight names it, no reservation yet
SHARED = _key("tvmaze", 7)  # a failed acquisition names it with an imported episode
SPECIAL = _key("tvmaze", 8)  # a TVmaze special
NEW = _key("tvmaze", 9)  # genuinely new: the agreeing listing adds it after the run

DUPLICATES = {
    FREE: 4,
    FILED: 5,
    GRABBED: 6,
    BLOCKED: 7,
    SWEPT: 8,
    RESERVED: 9,
    SHARED: 10,
    QUEUED: 11,
}


def _imported_episodes() -> tuple[EpisodeRecord, ...]:
    return (
        EpisodeRecord(MediaItem(IMPORTED, "s01e01"), 1, 1, (1,), air_date=date(2020, 1, 1)),
        EpisodeRecord(MediaItem(IMPORTED, "s01e02"), 1, 2, (2,), air_date=date(2020, 1, 2)),
        EpisodeRecord(MediaItem(IMPORTED, "s01e03"), 1, 3, (3,), air_date=date(2020, 1, 3)),
        EpisodeRecord(MediaItem(IMPORTED, "s02e01"), 2, 1, (4,), air_date=date(2020, 2, 1)),
    )


def _listing(*episodes: tuple[int, int, int, date | None]) -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES,
        "One Piece",
        (MetadataIdentifier("tvmaze", "1505"),),
        episodes=tuple(
            EpisodeMetadata(MetadataIdentifier("tvmaze", str(tvmaze)), season, number, "", aired)
            for tvmaze, season, number, aired in episodes
        ),
    )


def _store(engine: Engine, target: LibraryTarget, listing: MetadataResult) -> None:
    TargetMetadataStore(engine).record(StoredTargetMetadata(target, listing, "prod-tvmaze", NOW))


def _job(session: Session, state: str) -> int:
    job = JobRow(
        kind="search",
        request_json="{}",
        state=state,
        created=NOW,
        message="",
        result_json="{}",
    )
    session.add(job)
    session.flush()
    return job.id


def _search(session: Session, identifier: str, state: str, keys: list[str]) -> None:
    session.add(
        SearchOperationRow(
            id=identifier,
            job_id=_job(session, state),
            owner="tv",
            target_key=IMPORTED.key,
            category="",
            item_keys_json=json.dumps(keys),
            phase="done" if state == "completed" else "searching",
            generation=1,
            deadline=NOW,
            cancel_requested=False,
            reused=False,
            outcome="",
        )
    )
    session.flush()


def _acquisition(session: Session, state: str, keys: list[str], *, release: bool) -> int:
    row = AcquisitionRow(
        owner="tv",
        target_key=IMPORTED.key,
        state=state,
        query="One Piece",
        message="",
        profile_key="default",
        format_score=0,
        release_title="One.Piece.S01E06" if release else None,
    )
    session.add(row)
    session.flush()
    for position, key in enumerate(keys):
        session.add(AcquisitionItemRow(acquisition_id=row.id, item_key=key, position=position))
    session.add(AcquisitionHistoryRow(acquisition_id=row.id, state=state, message="", recorded=NOW))
    session.flush()
    return row.id


def _seed(database: Path) -> Engine:
    migrate(database)
    engine = create_library_engine(database)
    library = LibraryStore(engine=engine)
    monitoring = ItemMonitoringStore(engine)
    library.add_tv(
        TvRecord(
            IMPORTED,
            "One Piece",
            (),
            (
                *_imported_episodes(),
                *(
                    EpisodeRecord(MediaItem(IMPORTED, key), 1, number, air_date=date(2020, 1, 10))
                    for key, number in DUPLICATES.items()
                ),
                EpisodeRecord(MediaItem(IMPORTED, SPECIAL), 0, 1, air_date=date(2020, 1, 5)),
                EpisodeRecord(MediaItem(IMPORTED, NEW), 2, 2, air_date=date(2020, 2, 8)),
            ),
            tvdb_id=81797,
        )
    )
    # A series added from TVmaze: its TVmaze keys are its own numbering.
    library.add_tv(
        TvRecord(
            NATIVE,
            "Native",
            (),
            (EpisodeRecord(MediaItem(NATIVE, _key("tvmaze", 50)), 1, 1),),
        )
    )
    # Two provider numberings and no imported key to say which is right.
    library.add_tv(
        TvRecord(
            MIXED,
            "Mixed",
            (),
            (
                EpisodeRecord(MediaItem(MIXED, _key("tvdb", 60)), 1, 1),
                EpisodeRecord(MediaItem(MIXED, _key("tvmaze", 61)), 2, 1),
            ),
        )
    )
    # The listing the last refresh stored: it numbers the held episodes as
    # TVDB does and adds NEW after them.
    _store(
        engine,
        IMPORTED,
        _listing(
            (8, 0, 1, date(2020, 1, 5)),
            *((100 + n, 1, n, date(2020, 1, n)) for n in range(1, 4)),
            (104, 2, 1, date(2020, 2, 1)),
            (9, 2, 2, date(2020, 2, 8)),
        ),
    )
    monitoring.record(ItemMonitoring(IMPORTED, "s01e01", True))
    monitoring.record(ItemMonitoring(IMPORTED, "s01e02", False))
    for key in (*DUPLICATES, SPECIAL, NEW):
        monitoring.record(ItemMonitoring(IMPORTED, key, key != BLOCKED))
    ItemFileStore(engine).record(
        ItemFile(None, IMPORTED, FILED, "/tv/One Piece/x.mkv", "hdtv-720p", Revision())
    )
    with Session(engine) as session, session.begin():
        _acquisition(session, "grabbed", [GRABBED], release=True)
        _acquisition(session, "failed", [SWEPT], release=False)
        _acquisition(session, "failed", [SHARED, "s01e01"], release=False)
        _search(session, "done", "completed", [SWEPT])
        _search(session, "live", "running", [QUEUED])
        session.add(
            SearchReservationRow(
                owner="tv", target_key=IMPORTED.key, item_key=RESERVED, operation_id="live"
            )
        )
        session.add(
            ReleaseBlocklistRow(
                owner="tv",
                target_key=IMPORTED.key,
                item_keys_json=json.dumps([BLOCKED]),
                title="One.Piece.S01E07",
                protocol="torrent",
                reason="refused",
                created=NOW,
            )
        )
        session.add(
            SearchSweepItemRow(
                owner="tv",
                target_key=IMPORTED.key,
                item_key=SWEPT,
                attempts=1,
                last_searched=NOW,
                next_due=NOW,
            )
        )
    return engine


def _keys(engine: Engine, target: LibraryTarget) -> set[str]:
    return {episode.item.key for episode in LibraryStore(engine=engine).tv_record(target).episodes}


def _by_target(repairs: tuple[SeriesRepair, ...]) -> dict[LibraryTarget, SeriesRepair]:
    return {repair.target: repair for repair in repairs}


def test_the_repair_removes_only_unreferenced_duplicates_and_their_leftovers(
    tmp_path: Path,
) -> None:
    engine = _seed(tmp_path / "library.db")
    before = {target: _keys(engine, target) for target in (IMPORTED, NATIVE, MIXED)}

    planned = _by_target(repair_catalogs(engine))

    # A dry run reports and changes nothing.
    assert {target: _keys(engine, target) for target in before} == before
    assert set(planned) == {IMPORTED, MIXED}
    imported = planned[IMPORTED]
    assert imported.numbering == "tvdb"
    assert {note.key for note in imported.removed} == {FREE, SWEPT, SPECIAL}
    # Files, grabbed acquisitions, blocklist entries, searches in flight and a
    # failed acquisition naming an episode that stays are references.
    assert {note.key for note in imported.kept} == {
        FILED,
        GRABBED,
        BLOCKED,
        RESERVED,
        QUEUED,
        SHARED,
    }
    assert {note.key for note in imported.unmonitored} == {
        FILED,
        GRABBED,
        RESERVED,
        QUEUED,
        SHARED,
    }
    assert [(note.season, note.number) for note in imported.kept if note.key == FILED] == [(1, 5)]
    assert imported.new == 1
    assert imported.basis == "the stored listing agrees"
    assert (len(imported.acquisitions), imported.searches) == (1, ("done",))
    assert "mixes numberings" in planned[MIXED].skipped

    applied = _by_target(repair_catalogs(engine, apply=True))

    assert applied == planned
    assert _keys(engine, IMPORTED) == before[IMPORTED] - {FREE, SWEPT, SPECIAL}
    assert _keys(engine, NATIVE) == before[NATIVE]
    assert _keys(engine, MIXED) == before[MIXED]
    flags = {s.item_key: s.monitored for s in ItemMonitoringStore(engine).list(IMPORTED)}
    assert not {FREE, SWEPT, SPECIAL} & set(flags)
    assert not any(flags[key] for key in (FILED, GRABBED, BLOCKED, RESERVED, QUEUED, SHARED))
    assert flags["s01e01"] and flags[NEW]
    with Session(engine) as session:
        assert session.scalars(select(SearchSweepItemRow.item_key)).all() == []
        assert set(session.scalars(select(SearchOperationRow.id)).all()) == {"live"}
        # The finished search's job went with it.
        assert session.scalars(select(JobRow.state)).all() == ["running"]
        # SWEPT's failed acquisition went; SHARED's names s01e01 too, so stays.
        states = session.scalars(select(AcquisitionRow.state)).all()
        assert sorted(states) == ["failed", "grabbed"]
        shared = select(AcquisitionItemRow.item_key).join(
            AcquisitionRow, AcquisitionRow.id == AcquisitionItemRow.acquisition_id
        )
        assert set(session.scalars(shared.where(AcquisitionRow.state == "failed"))) == {
            SHARED,
            "s01e01",
        }
        # The removed acquisition's history went with it; the others' stayed.
        assert len(session.scalars(select(AcquisitionHistoryRow.id)).all()) == 2
    assert ItemFileStore(engine).get(IMPORTED, FILED) is not None

    # A second run has nothing left to change.
    again = _by_target(repair_catalogs(engine, apply=True))
    assert not again[IMPORTED].changes
    assert again[IMPORTED].kept == imported.kept


def test_a_refused_or_missing_listing_leaves_every_foreign_episode_a_duplicate(
    tmp_path: Path,
) -> None:
    """One Piece in production: the import kept no air dates, and TVmaze runs
    its seasons far beyond TVDB's. Its foreign episodes lie "after" the held
    run, but the stored listing places TVDB's seasons differently, so all of
    them are duplicates; without a stored listing nothing accounts for them."""

    migrate(tmp_path / "library.db")
    engine = create_library_engine(tmp_path / "library.db")
    library = LibraryStore(engine=engine)
    held = [(s, n) for s in (1, 2) for n in (1, 2, 3)]
    tvmaze = [(s, n) for s in range(1, 6) for n in range(1, 4)]
    beyond = [(s, n) for s, n in tvmaze if s > 2]
    for target in (IMPORTED, NATIVE, MIXED):
        library.add_tv(
            TvRecord(
                target,
                "One Piece",
                (),
                (
                    *(
                        EpisodeRecord(MediaItem(target, f"s{s:02}e{n:02}"), s, n, ())
                        for s, n in held
                    ),
                    *(
                        EpisodeRecord(MediaItem(target, _key("tvmaze", s * 100 + n)), s, n)
                        for s, n in beyond
                    ),
                ),
                tvdb_id=81797,
            )
        )
    # TVmaze's season 1 runs on where TVDB's season 2 begins.
    _store(
        engine,
        IMPORTED,
        _listing(
            *((n, 1, n, None) for n in range(1, 7)),
            *((s * 100 + n, s, n, None) for s, n in beyond),
        ),
    )

    # TVmaze numbers MIXED as TVDB does: its foreign episodes are the new ones.
    _store(
        engine,
        MIXED,
        _listing(
            *((s * 10 + n, s, n, None) for s, n in held),
            *((s * 100 + n, s, n, None) for s, n in beyond),
        ),
    )

    repairs = _by_target(repair_catalogs(engine))

    # Listed though nothing changes, so the dry run shows what it judged new.
    agreeing = repairs[MIXED]
    assert (agreeing.removed, agreeing.new) == ((), len(beyond))
    refused = repairs[IMPORTED]
    assert {(note.season, note.number) for note in refused.removed} == set(beyond)
    assert refused.new == 0
    assert "places 3 of its 6 episodes" in refused.basis
    unaccounted = repairs[NATIVE]
    assert {(note.season, note.number) for note in unaccounted.removed} == set(beyond)
    assert unaccounted.basis.startswith("no stored listing")


def test_absolute_numbers_are_restored_from_an_earlier_database_without_overwriting(
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "rehearsal.db"
    migrate(source_path)
    source_engine = create_library_engine(source_path)
    LibraryStore(engine=source_engine).add_tv(
        TvRecord(
            IMPORTED,
            "One Piece",
            (),
            tuple(replace_date(episode, None) for episode in _imported_episodes()),
            tvdb_id=81797,
        )
    )
    source_engine.dispose()
    engine = _seed(tmp_path / "library.db")
    library = LibraryStore(engine=engine)
    record = library.tv_record(IMPORTED)
    live = {
        "s01e01": (),  # lost: restored
        "s01e02": (9,),  # a different live number: a conflict, kept
        "s01e03": (),  # lost, but another episode now holds 3: a conflict
        "s02e01": (),  # lost: restored
    }
    library.replace_tv(
        TvRecord(
            record.target,
            record.title,
            record.aliases,
            tuple(
                EpisodeRecord(
                    episode.item,
                    episode.season,
                    episode.number,
                    live.get(episode.item.key, (3,) if episode.item.key == FILED else ()),
                    air_date=episode.air_date,
                )
                for episode in record.episodes
            ),
            tvdb_id=record.tvdb_id,
        )
    )
    source = open_source_database(source_path)

    repair = _by_target(repair_catalogs(engine, apply=True, source=source))[IMPORTED]

    assert [(note.key, note.detail) for note in repair.restored] == [
        ("s01e01", "1"),
        ("s02e01", "4"),
    ]
    assert {note.key for note in repair.conflicts} == {"s01e02", "s01e03"}
    # The rehearsal stores no air dates: nothing to compare, nothing changed.
    assert (repair.dates_differ, repair.dates_only_in_source) == (0, 0)
    absolutes = {e.item.key: e.absolute_numbers for e in library.tv_record(IMPORTED).episodes}
    assert absolutes["s01e01"] == (1,)
    assert absolutes["s01e02"] == (9,)
    assert absolutes["s01e03"] == ()
    assert absolutes["s02e01"] == (4,)
    # The source is only read.
    with pytest.raises(Exception, match="readonly"):
        LibraryStore(engine=source).remove_tv(IMPORTED)
    source.dispose()


def replace_date(episode: EpisodeRecord, value: date | None) -> EpisodeRecord:
    return EpisodeRecord(
        episode.item, episode.season, episode.number, episode.absolute_numbers, air_date=value
    )


def test_the_cli_repair_is_a_dry_run_unless_applied_and_needs_the_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "library.db"
    _seed(database).dispose()

    assert main(["--database", str(database), "catalog", "repair-duplicates"]) == 0
    dry = json.loads(capsys.readouterr().out)
    assert (dry["applied"], dry["removed"], dry["unmonitored"]) == (False, 3, 5)
    series = {row["target"]: row for row in dry["series"]}
    assert series["tv/one-piece"]["removed"] == 3
    assert {"key": FILED, "season": 1, "number": 5} in series["tv/one-piece"]["kept"]

    assert main(["--database", str(database), "catalog", "repair-duplicates", "--apply"]) == 0
    assert json.loads(capsys.readouterr().out)["removed"] == 3
    assert main(["--database", str(database), "catalog", "repair-duplicates", "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["removed"] == 0
    missing = tmp_path / "nothing.db"
    argv = ["--database", str(database), "catalog", "repair-duplicates", "--restore-from"]
    assert main([*argv, str(missing)]) == 1
    assert "no database at" in capsys.readouterr().err
    # A source this version cannot read is refused before anything is written.
    unreadable = tmp_path / "old.db"
    sqlite3.connect(unreadable).close()
    assert main([*argv, str(unreadable), "--apply"]) == 1
    assert "must be a copy at this version's schema" in capsys.readouterr().err

    assert main(["--server", "http://127.0.0.1:1", "catalog", "repair-duplicates"]) == 1
    assert "needs --database" in capsys.readouterr().err


def test_the_repair_drops_the_scene_numbers_of_the_duplicates_it_removes(tmp_path: Path) -> None:
    """A removed duplicate's scene numbers go with it; a kept episode's stay."""

    engine = _seed(tmp_path / "library.db")
    store = LibraryStore(engine=engine)
    entered = (SceneNumber("s01e01", 2, 1), SceneNumber(FREE, 2, 2))
    store.replace_tv(replace(store.tv_record(IMPORTED), scene_numbers=entered))

    applied = _by_target(repair_catalogs(engine, apply=True))

    assert FREE in {note.key for note in applied[IMPORTED].removed}
    assert store.tv_record(IMPORTED).scene_numbers == (SceneNumber("s01e01", 2, 1),)
