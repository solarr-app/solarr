"""A release named only by a season's own title is that season's pack.

Upstream (Sonarr ``develop`` 77ef058dc): ``DownloadDecisionMaker`` falls back
to ``Parser.ParseSeasonTitle`` when ``ParseTitle`` reads nothing, and
``ParsingService.MapSeasonNumber`` takes the season from the scene mapping
the title matches; with no mapped season the release maps to no episodes.
Solarr's scene mapping is a season-scoped alias (``TitleAlias.season``).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from solarr.media import (
    ClaimCoordinator,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    TitleAlias,
    TvModule,
    TvRecord,
)
from solarr.queue import AcquisitionState
from solarr.storage.database import LibraryStore, create_library_engine, migrate

from .test_acquisition import Pipeline, _build_pipeline

SHOW = LibraryTarget("tv", "curse-show")
_PACK = "[Group] Series Title Curse (BD 1280x720 x264 AAC)"
_SEASON_TWO = ("s02e01", "s02e02", "s02e03")


def _episode(season: int, number: int) -> EpisodeRecord:
    return EpisodeRecord(
        MediaItem(SHOW, f"s{season:02d}e{number:02d}"), season, number, air_date=date(2020, 1, 1)
    )


def _record(*aliases: TitleAlias) -> TvRecord:
    return TvRecord(
        SHOW,
        "Series Title",
        aliases,
        (*(_episode(1, n) for n in (1, 2, 3)), *(_episode(2, n) for n in (1, 2, 3))),
        tvdb_id=4343,
    )


def _claimed(record: TvRecord, name: str, *, path: bool = False) -> set[tuple[str, ...]]:
    coordinator = ClaimCoordinator((TvModule("tv", (record,)),))
    claims = coordinator.resolve_path(name) if path else coordinator.resolve(name)
    return {tuple(sorted(item.key for item in claim.items)) for claim in claims}


def test_a_season_title_claims_exactly_the_season_its_alias_is_scoped_to() -> None:
    record = _record(TitleAlias("Series Title Curse", season=2))

    assert _claimed(record, _PACK) == {_SEASON_TWO}
    # Punctuation the title keeps does not change which alias it names.
    assert _claimed(record, "[Group] Series Title: Curse [Dual Audio 10bit 1080p][HEVC-x265]") == {
        _SEASON_TWO
    }


def test_a_season_title_is_judged_as_a_season_pack() -> None:
    module = TvModule("tv", (_record(TitleAlias("Series Title Curse", season=2)),))
    (claim,) = ClaimCoordinator((module,)).resolve(_PACK)
    single = frozenset((MediaItem(SHOW, "s02e02"),))

    assert module.claim_refusal(claim, single, date(2026, 1, 1)) == (
        "a full season pack, not the requested episode"
    )
    assert module.claim_preference(claim)[0] == 1


def test_a_season_title_with_no_scoped_alias_claims_nothing() -> None:
    # The same name, with the alias held for no season, names no season.
    assert _claimed(_record(TitleAlias("Series Title Curse")), _PACK) == set()
    # Nor does a name that is only the series' own title, or one no title binds.
    scoped = _record(TitleAlias("Series Title Curse", season=2))
    assert _claimed(scoped, "[Group] Series Title (BD 1280x720 x264 AAC)") == set()
    assert _claimed(scoped, "[Group] Series Title Other Arc (BD 1280x720 x264 AAC)") == set()


def test_a_season_title_another_series_also_binds_claims_nothing() -> None:
    """The name may be the other series' own release: that series reads no
    season in it and makes no claim, so this one would be its only claimant."""
    other = LibraryTarget("tv", "curse-spinoff")
    spinoff = TvRecord(
        other,
        "Series Title Curse",
        (),
        (EpisodeRecord(MediaItem(other, "s01e01"), 1, 1, air_date=date(2020, 1, 1)),),
        tvdb_id=4344,
    )
    record = _record(TitleAlias("Series Title Curse", season=2))

    assert ClaimCoordinator((TvModule("tv", (record, spinoff)),)).resolve(_PACK) == frozenset()
    assert ClaimCoordinator((TvModule("tv", (spinoff, record)),)).resolve(_PACK) == frozenset()
    # Alone in the library the alias names the season as before.
    assert _claimed(record, _PACK) == {_SEASON_TWO}


def test_an_extra_or_a_path_is_never_read_as_a_season_title() -> None:
    record = _record(TitleAlias("Series Title Curse", season=2))

    assert _claimed(record, "[Group] Series Title Curse (OVA)") == set()
    # Upstream reads season titles from release names only; a file is
    # matched by its own numbering when it is imported.
    assert _claimed(record, _PACK, path=True) == set()
    assert _claimed(record, f"downloads/{_PACK}/{_PACK}.mkv", path=True) == set()


def test_a_name_the_parser_reads_is_not_also_a_season_title() -> None:
    record = _record(TitleAlias("Series Title Curse", season=2))

    assert _claimed(record, "[Group] Series Title Curse - 02 (1080p)") == {("s02e02",)}


def _pipeline(tmp_path: Path, record: TvRecord) -> Pipeline:
    database = tmp_path / "library.db"
    migrate(database)
    seeding = LibraryStore(engine=create_library_engine(database))
    seeding.add_tv(record)
    seeding.close()
    return _build_pipeline(tmp_path, catalog="titles:" + _PACK, seed=False)


def test_a_season_search_grabs_the_pack_its_season_title_names(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path, _record(TitleAlias("Series Title Curse", season=2)))

    record = pipeline.service.start(SHOW, _SEASON_TWO)

    assert record.state is AcquisitionState.GRABBED
    assert record.release is not None and record.release.title == _PACK
    assert record.item_keys == _SEASON_TWO


def test_a_season_search_never_grabs_a_season_title_for_another_season(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path, _record(TitleAlias("Series Title Curse", season=2)))

    (candidate,) = pipeline.service.candidates(SHOW, ("s01e01", "s01e02", "s01e03"))

    assert not candidate.accepted
    assert not candidate.grabbable


def test_a_season_title_without_a_season_is_refused(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path, _record(TitleAlias("Series Title Curse")))

    (candidate,) = pipeline.service.candidates(SHOW, _SEASON_TWO)

    assert not candidate.accepted
    assert not candidate.grabbable
    assert candidate.reason == "no claim covers this target"
