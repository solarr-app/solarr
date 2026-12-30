"""Season searches find and grab packs as upstream's do (ADR-0061).

Sonarr ``develop`` @ cab419a: ``ReleaseSearchService.SeasonSearch`` searches a
group of several episodes by season; ``EpisodeRequestedSpecification`` takes
any release touching a requested episode, ``UpgradeDiskSpecification`` checks
every episode file it covers, ``FullSeasonSpecification`` refuses a pack with
an unaired episode, ``SingleEpisodeSearchMatchSpecification`` a pack for one
episode, and ``DownloadDecisionComparer.CompareEpisodeCount`` prefers a full
season at equal quality and score.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import Barrier, Lock
from typing import cast

import pytest

from solarr.files.records import ItemFile
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    TargetEvaluation,
    TargetProvenance,
    TitleAlias,
    TvModule,
    TvRecord,
)
from solarr.plugins.channel import ScriptedCall
from solarr.quality.sizes import SizeLimit
from solarr.queue import AcquisitionState
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr_parser import InterpretationShape, ParsedRelease, parse
from solarr_plugin_api import (
    IndexerQuery,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
    Release,
)

from .test_acquisition import Pipeline, Seams, _build_pipeline

SHOW = LibraryTarget("tv", "pack-show")
_PAST = date(2020, 1, 1)
_FUTURE = datetime.now(UTC).date() + timedelta(days=30)


def _episode(season: int, number: int, aired: date | None = _PAST) -> EpisodeRecord:
    return EpisodeRecord(
        MediaItem(SHOW, f"s{season:02d}e{number:02d}"), season, number, air_date=aired
    )


_RECORD = TvRecord(
    SHOW,
    "Pack Show",
    (TitleAlias("Paquete"),),
    (
        _episode(0, 1),
        _episode(0, 2),
        _episode(1, 1),
        _episode(1, 2),
        _episode(1, 3),
        _episode(2, 1),
        _episode(2, 2),
        _episode(2, 3, _FUTURE),
    ),
    tvdb_id=4242,
    imdb_id="tt0000042",
)


def _items(*keys: str) -> tuple[MediaItem, ...]:
    return tuple(MediaItem(SHOW, key) for key in keys)


def _pipeline(tmp_path: Path, *titles: str, seams: Seams | None = None) -> Pipeline:
    database = tmp_path / "library.db"
    migrate(database)
    seeding = LibraryStore(engine=create_library_engine(database))
    seeding.add_tv(_RECORD)
    seeding.close()
    return _build_pipeline(tmp_path, catalog="titles:" + "|".join(titles), seed=False, seams=seams)


# -- the module's queries and claim rules ------------------------------------


def test_several_episodes_of_a_season_are_one_season_query_per_title() -> None:
    module = TvModule("tv", (_RECORD,))
    queries = module.search_queries(_items("s01e03", "s01e02"))
    ids = (MetadataIdentifier("tvdb", "4242"), MetadataIdentifier("imdb", "tt0000042"))
    assert queries == (
        IndexerQuery(
            "Pack Show S01",
            (5000,),
            title="Pack Show",
            search_title="Pack Show",
            season=1,
            identifiers=ids,
            kind="tv",
        ),
        IndexerQuery(
            "Paquete S01", (5000,), title="Paquete", search_title="Paquete", season=1, kind="tv"
        ),
    )
    assert module.search_query(_items("s01e02")) == "Pack Show S01E02"
    assert module.search_queries(_items("s01e02"))[0].episode == 2


def test_a_season_titled_alias_searches_its_season_by_number_as_upstream_does() -> None:
    """Upstream searches a scene name tied to a season as ``q=<name>&season=<n>``.

    ``ReleaseSearchService`` numbers it by the episodes' season when the mapping
    states no scene season, and its request generators never send a season's
    title without a season. A pack named only by the season's title is found by
    RSS or a manual search, there as here.
    """

    record = TvRecord(
        SHOW,
        "Pack Show",
        (TitleAlias("Pack Show Curse", 2),),
        _RECORD.episodes,
        tvdb_id=_RECORD.tvdb_id,
    )
    queries = TvModule("tv", (record,)).search_queries(_items("s02e01", "s02e02"))
    assert [(query.title, query.season, query.episode) for query in queries] == [
        ("Pack Show", 2, None),
        ("Pack Show Curse", 2, None),
    ]


def test_specials_and_single_episodes_are_episode_queries_never_a_season() -> None:
    module = TvModule("tv", (replace_aliases(_RECORD),))
    queries = module.search_queries(_items("s00e01", "s00e02", "s02e01"))
    assert [(query.query, query.season, query.episode) for query in queries] == [
        ("Pack Show S00E01", 0, 1),
        ("Pack Show S00E02", 0, 2),
        ("Pack Show S02E01", 2, 1),
    ]


def test_every_scope_runs_under_the_canonical_title_before_any_alternate_one() -> None:
    module = TvModule("tv", (_RECORD,))
    queries = module.search_queries(_items("s01e01", "s02e01", "s00e01"))
    assert [query.query for query in queries] == [
        "Pack Show S00E01",
        "Pack Show S01E01",
        "Pack Show S02E01",
        "Paquete S00E01",
        "Paquete S01E01",
        "Paquete S02E01",
    ]


def test_alternate_title_queries_stop_at_the_query_cap() -> None:
    titles = tuple(TitleAlias(f"Other Name {index}") for index in range(7))
    record = TvRecord(SHOW, "Pack Show", titles, _RECORD.episodes)
    queries = TvModule("tv", (record,)).search_queries(_items("s01e01", "s02e01", "s00e01"))
    # Eight titles by three scopes would be 24 requests per indexer.
    assert len(queries) == 16
    assert [query.title for query in queries[:3]] == ["Pack Show"] * 3
    many = TvRecord(
        SHOW, "Pack Show", titles, tuple(_episode(0, number) for number in range(1, 21))
    )
    specials = tuple(f"s00e{number:02d}" for number in range(1, 21))
    # A request of more scopes than the cap still searches each of them once.
    queries = TvModule("tv", (many,)).search_queries(_items(*specials))
    assert [query.title for query in queries] == ["Pack Show"] * 20


def replace_aliases(record: TvRecord) -> TvRecord:
    return TvRecord(record.target, record.title, (), record.episodes, tvdb_id=record.tvdb_id)


def _claim(module: TvModule, title: str) -> MediaClaim:
    from solarr.media import DEFAULT_VIDEO_READER

    claims = module.claims(
        TargetEvaluation(SHOW, TargetProvenance.SCOPED),
        (DEFAULT_VIDEO_READER.wrap(_parsed(title)),),
    )
    return module.select(SHOW, claims)[0]


def _parsed(title: str) -> ParsedRelease:
    parsed = parse(title)
    assert parsed is not None
    return parsed


def test_claim_rules_for_packs() -> None:
    module = TvModule("tv", (_RECORD,))
    today = datetime.now(UTC).date()
    season_one = _claim(module, "Pack.Show.S01.1080p.BluRay.x264-GRP")
    two = frozenset(_items("s01e02", "s01e03"))
    assert module.claim_mismatch(season_one, two) is None
    assert module.claim_refusal(season_one, two, today) is None
    assert module.claim_refusal(season_one, frozenset(_items("s01e02")), today) == (
        "a full season pack, not the requested episode"
    )
    # A pack the request covers wholly is the request, however small.
    assert module.claim_refusal(season_one, frozenset(season_one.items), today) is None

    unaired = _claim(module, "Pack.Show.S02.1080p.BluRay.x264-GRP")
    assert module.claim_refusal(unaired, frozenset(_items("s02e01", "s02e02")), today) == (
        "the full season pack includes episodes that have not aired yet"
    )
    assert module.claim_refusal(unaired, frozenset(_items("s02e01")), _FUTURE) == (
        "a full season pack, not the requested episode"
    )
    # Dated today may not have aired yet: the Wanted lists' rule (``unreleased``).
    assert module.claim_refusal(unaired, frozenset(_items("s02e01", "s02e02")), _FUTURE) == (
        "the full season pack includes episodes that have not aired yet"
    )
    after = _FUTURE + timedelta(days=1)
    assert module.claim_refusal(unaired, frozenset(_items("s02e01", "s02e02")), after) is None

    specials = _claim(module, "Pack.Show.S00.1080p.BluRay.x264-GRP")
    assert module.claim_mismatch(specials, frozenset(_items("s00e01"))) == (
        "specials are never taken as a season pack"
    )
    # A pack of several seasons is refused automatically, never outright: a
    # person may grab it (upstream's v5 MultiSeasonSpecification).
    several = _claim(module, "Pack.Show.S01-S02.1080p.BluRay.x264-GRP")
    assert module.claim_mismatch(several, two) is None
    assert module.claim_refusal(several, two, today) == (
        "a pack of several seasons is not grabbed automatically; "
        "grab it from a manual search to import every season"
    )


def test_an_undated_episode_bars_a_pack_only_in_a_series_that_dates_its_episodes() -> None:
    today = datetime.now(UTC).date()
    undated = tuple(EpisodeRecord(e.item, e.season, e.number) for e in _RECORD.episodes)
    catalog = TvModule("tv", (TvRecord(SHOW, "Pack Show", (), undated),))
    pack = _claim(catalog, "Pack.Show.S01.1080p.BluRay.x264-GRP")
    assert catalog.claim_refusal(pack, frozenset(_items("s01e01", "s01e02")), today) is None
    dated = TvModule("tv", (TvRecord(SHOW, "Pack Show", (), (*undated[:-1], _episode(2, 3))),))
    pack = _claim(dated, "Pack.Show.S02.1080p.BluRay.x264-GRP")
    assert dated.claim_refusal(pack, frozenset(_items("s02e01", "s02e02")), today) == (
        "the full season pack includes episodes that have not aired yet"
    )


def test_a_full_season_is_preferred_then_fewer_episodes_or_more_for_anime() -> None:
    module = TvModule("tv", (_RECORD,))
    pack = module.claim_preference(_claim(module, "Pack.Show.S01.1080p.WEB-DL-GRP"))
    double = module.claim_preference(_claim(module, "Pack.Show.S01E01E02.1080p.WEB-DL-GRP"))
    single = module.claim_preference(_claim(module, "Pack.Show.S01E01.1080p.WEB-DL-GRP"))
    assert pack > single > double
    anime = TvModule(
        "tv",
        (
            TvRecord(
                SHOW,
                "Pack Show",
                (),
                _RECORD.episodes,
                preferred_shape=InterpretationShape.ABSOLUTE_EPISODE,
            ),
        ),
    )
    assert anime.claim_preference(
        _claim(anime, "Pack.Show.S01E01E02.1080p.WEB-DL-GRP")
    ) > anime.claim_preference(_claim(anime, "Pack.Show.S01E01.1080p.WEB-DL-GRP"))


def test_of_equal_episode_counts_the_lowest_first_episode_is_preferred() -> None:
    # Upstream's CompareEpisodeNumber, after CompareEpisodeCount.
    module = TvModule("tv", (_RECORD,))
    first = module.claim_preference(_claim(module, "Pack.Show.S01E01.1080p.WEB-DL-GRP"))
    second = module.claim_preference(_claim(module, "Pack.Show.S01E02.1080p.WEB-DL-GRP"))

    assert first > second


# -- acquisition ---------------------------------------------------------------

_PACK = "Pack.Show.S01.1080p.BluRay.x264-GRP"
_SINGLE = "Pack.Show.S01E02.1080p.BluRay.x264-GRP"


def test_a_season_search_grabs_a_pack_that_upgrades_every_episode_it_covers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The single episode is offered first and equally seeded, so only the
    # pack preference puts the pack ahead at equal quality and score.
    pipeline = _pipeline(tmp_path, _SINGLE, _PACK)
    pipeline.files.record(ItemFile(None, SHOW, "s01e01", "/tv/e01.mkv", "hdtv-720p"))
    asked: list[IndexerQuery] = []

    def recorded(call: ScriptedCall) -> object:
        assert isinstance(call.arguments[0], IndexerQuery)
        asked.append(call.arguments[0])
        return call.proceed()

    pipeline.channel.scripts[("*", "search")] = recorded

    record = pipeline.service.start(SHOW, ("s01e02", "s01e03"))

    assert record.state is AcquisitionState.GRABBED
    assert record.release is not None and record.release.title == _PACK
    # The grab acquires what the pack covers, the present episode included.
    assert record.item_keys == ("s01e01", "s01e02", "s01e03")
    assert [(query.query, query.season, query.episode) for query in asked] == [
        ("Pack Show S01", 1, None),
        ("Paquete S01", 1, None),
    ]


def test_a_pack_that_would_downgrade_a_covered_file_is_refused(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path, _PACK, _SINGLE)
    pipeline.files.record(ItemFile(None, SHOW, "s01e01", "/tv/e01.mkv", "bluray-2160p"))

    record = pipeline.service.start(SHOW, ("s01e02", "s01e03"))

    assert record.release is not None and record.release.title == _SINGLE
    assert record.item_keys == ("s01e02",)
    pack = pipeline.service.candidates(SHOW, ("s01e02", "s01e03"))
    refused = next(candidate for candidate in pack if candidate.release.title == _PACK)
    assert not refused.accepted and refused.grabbable
    assert refused.reason == (
        "the pack would add or improve 2 of its 3 episodes, and all are required: "
        "Bluray-1080p scoring 0 does not improve on the present Bluray-2160p scoring 0"
    )


@pytest.mark.parametrize(
    ("titles", "request_keys", "reason", "grabbable"),
    (
        (
            ("Pack.Show.S02.1080p.BluRay.x264-GRP",),
            ("s02e01", "s02e02"),
            "the full season pack includes episodes that have not aired yet",
            True,
        ),
        ((_PACK,), ("s01e02",), "a full season pack, not the requested episode", True),
        (
            ("Pack.Show.S00.1080p.BluRay.x264-GRP",),
            ("s00e01", "s00e02"),
            "specials are never taken as a season pack",
            False,
        ),
        (
            ("Pack.Show.S01E01.1080p.BluRay.x264-GRP",),
            ("s01e02", "s01e03"),
            "the preferred reading covers S01E01, not the requested items",
            False,
        ),
    ),
)
def test_refused_packs_say_why(
    tmp_path: Path,
    titles: tuple[str, ...],
    request_keys: tuple[str, ...],
    reason: str,
    grabbable: bool,
) -> None:
    pipeline = _pipeline(tmp_path, *titles)

    record = pipeline.service.start(SHOW, request_keys)
    (candidate,) = pipeline.service.candidates(SHOW, request_keys)

    assert record.state is AcquisitionState.FAILED
    assert (candidate.accepted, candidate.reason, candidate.grabbable) == (False, reason, grabbable)


def test_a_pack_covering_an_unmonitored_or_downloading_episode_is_refused(
    tmp_path: Path,
) -> None:
    pipeline = _pipeline(tmp_path, _PACK, "Pack.Show.S01E01.1080p.BluRay.x264-GRP")
    pipeline.details.monitor_item(SHOW, "s01e01", monitored=False)
    (pack, _single) = pipeline.service.candidates(SHOW, ("s01e02", "s01e03"))
    assert pack.reason == "the release also covers unmonitored S01E01"

    pipeline.details.monitor_item(SHOW, "s01e01", monitored=True)
    first = pipeline.service.start(SHOW, ("s01e01",))
    assert first.release is not None and first.release.title.startswith("Pack.Show.S01E01")
    again = pipeline.service.start(SHOW, ("s01e02", "s01e03"))
    assert again.state is AcquisitionState.FAILED
    assert [rejection.reason for rejection in again.rejections] == [
        "the release also covers S01E01, already downloading",
        "the preferred reading covers S01E01, not the requested items",
    ]


def test_a_manual_grab_of_a_pack_acquires_the_whole_season(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path, _PACK)
    (candidate,) = pipeline.service.candidates(SHOW, ("s01e02",))
    assert not candidate.accepted and candidate.grabbable

    record = pipeline.service.grab(SHOW, ("s01e02",), candidate.release, candidate.indexer)

    assert record.state is AcquisitionState.GRABBED
    assert record.item_keys == ("s01e01", "s01e02", "s01e03")


def test_a_packs_size_is_judged_by_every_episode_it_covers(tmp_path: Path) -> None:
    def limits(target: LibraryTarget) -> dict[str, SizeLimit]:
        del target
        return {"bluray-1080p": SizeLimit(1)}

    def metadata(target: LibraryTarget) -> MetadataResult:
        del target
        return MetadataResult(
            MetadataKind.SERIES,
            "Pack Show",
            (MetadataIdentifier("tvdb", "4242"),),
            runtime_minutes=60,
        )

    pipeline = _pipeline(
        tmp_path, _PACK, seams=Seams(size_limits_for=limits, metadata_for=metadata)
    )

    def sized(call: ScriptedCall) -> object:
        return tuple(
            replace(release, size=150 * 1024 * 1024)
            for release in cast(tuple[Release, ...], call.proceed())
        )

    pipeline.channel.scripts[("*", "search")] = sized

    # 150 MB clears the 120-minute minimum of the two episodes asked for, and not
    # the 180 minutes of the three the pack holds.
    (candidate,) = pipeline.service.candidates(SHOW, ("s01e02", "s01e03"))

    assert "below" in candidate.reason and "180 min" in candidate.reason


_HDTV = "Pack.Show.S01E02.720p.HDTV.x264-OTHER"


def test_an_item_already_downloading_takes_another_release_only_as_an_upgrade(
    tmp_path: Path,
) -> None:
    """Upstream's QueueSpecification: never fetch a downloading item twice for nothing."""

    pipeline = _pipeline(tmp_path, _SINGLE, _HDTV)
    service = pipeline.service
    (hdtv,) = (c for c in service.candidates(SHOW, ("s01e02",)) if c.release.title == _HDTV)
    assert hdtv.acquisition_id is None
    hdtv_record = service.grab(SHOW, ("s01e02",), hdtv.release, hdtv.indexer)

    over_hdtv = {c.release.title: c for c in service.candidates(SHOW, ("s01e02",))}
    # A better release is an upgrade over the queued one; the queued release
    # itself is the same transfer, which the client reuses.
    assert over_hdtv[_SINGLE].accepted and over_hdtv[_HDTV].accepted

    upgrade = service.start(SHOW, ("s01e02",))
    assert upgrade.release is not None and upgrade.release.title == _SINGLE

    over_bluray = {c.release.title: c for c in service.candidates(SHOW, ("s01e02",))}
    refused = over_bluray[_HDTV]
    assert not refused.accepted and refused.grabbable
    # Named by label, and by what it downloads: no file is present yet.
    assert refused.reason == (
        "already downloading S01E02 in Bluray-1080p, which the profile does not replace with this release"
    )
    # The release being downloaded says so, so nobody grabs it a second time.
    assert {title: entry.acquisition_id for title, entry in over_bluray.items()} == {
        _HDTV: hdtv_record.id,
        _SINGLE: upgrade.id,
    }


def test_the_queued_pack_itself_is_not_refused_as_already_downloading(tmp_path: Path) -> None:
    """One live-acquisition rule for requested and extra items: the same release is exempt."""

    pipeline = _pipeline(tmp_path, _PACK)
    first = pipeline.service.start(SHOW, ("s01e02", "s01e03"))
    assert first.item_keys == ("s01e01", "s01e02", "s01e03")

    (again,) = pipeline.service.candidates(SHOW, ("s01e02", "s01e03"))

    assert again.accepted, again.reason


_EPISODE_ONE = "Pack.Show.S01E01.1080p.BluRay.x264-GRP"


def test_concurrent_searches_whose_choices_overlap_start_one_transfer(tmp_path: Path) -> None:
    """Searches reserve the items asked for, but a pack takes more.

    A season search for two episodes picks the pack (s01e01-s01e03) while an
    episode search for s01e01 picks the single: their reservations do not
    overlap, and both are judged before either grabs.
    """

    first_judgements = Barrier(2)
    judgements = 0
    counting = Lock()

    def rendezvous(target: LibraryTarget) -> dict[str, SizeLimit]:
        nonlocal judgements
        del target
        with counting:
            judgements += 1
            first = judgements <= 2
        if first:
            # Both searches judged before either dispatches.
            first_judgements.wait(5)
        return {}

    pipeline = _pipeline(tmp_path, _PACK, _EPISODE_ONE, seams=Seams(size_limits_for=rendezvous))
    with ThreadPoolExecutor(max_workers=2) as pool:
        season = pool.submit(pipeline.service.start, SHOW, ("s01e02", "s01e03"))
        episode = pool.submit(pipeline.service.start, SHOW, ("s01e01",))
        records = (season.result(10), episode.result(10))

    grabbed = [record for record in records if record.state is AcquisitionState.GRABBED]
    assert len(grabbed) == 1, [(record.item_keys, record.message) for record in records]
    [refused] = [record for record in records if record.state is not AcquisitionState.GRABBED]
    reasons = [rejection.reason for rejection in refused.rejections]
    assert any("already downloading" in reason for reason in reasons), reasons
    live = [
        record
        for record in pipeline.acquisitions.list(SHOW)
        if record.state is AcquisitionState.GRABBED
    ]
    assert len(live) == 1


def test_an_upgrade_run_does_not_search_an_item_its_own_grab_covered(tmp_path: Path) -> None:
    pipeline = _pipeline(tmp_path, "Pack.Show.S01E01E02.1080p.BluRay.x264-GRP")

    records = pipeline.upgrades.run(SHOW)

    covering = [record for record in records if "s01e02" in record.item_keys]
    assert [(record.item_keys, record.state) for record in covering] == [
        (("s01e01", "s01e02"), AcquisitionState.GRABBED)
    ]
