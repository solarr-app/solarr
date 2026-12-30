"""What a search that chose nothing says about itself, in its record and its log."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from solarr.acquisition.blocklist import BlocklistEntry, ReleaseIdentity
from solarr.media import EpisodeRecord, LibraryTarget, MediaItem
from solarr.plugins.channel import ScriptedCall
from solarr.policy.formats import CustomFormat, ReleaseTitleSpecification
from solarr.quality.definitions import QualityGroup, QualityProfile
from solarr.queue import AcquisitionRecord, SearchFailure
from solarr_plugin_api import Release
from tests.test_acquisition import Pipeline, Seams, _build_pipeline

FILM = LibraryTarget("movie", "blade-runner")
SHOW = LibraryTarget("tv", "show-name")


def _offer(pipeline: Pipeline, *releases: tuple[str, int]) -> None:
    """Every search answers these releases, each with its seeders."""

    def search(call: ScriptedCall) -> object:
        del call
        return tuple(
            Release(
                title,
                f"https://indexer.test/{index}.torrent",
                size=700,
                seeders=seeders,
                protocol="torrent",
            )
            for index, (title, seeders) in enumerate(releases)
        )

    pipeline.channel.scripts[("*", "search")] = search


def _require_score(pipeline: Pipeline, target: LibraryTarget) -> None:
    """A profile of two qualities whose minimum score takes both formats."""

    for key, term in (("dual", "DUAL"), ("hevc", "x265")):
        pipeline.formats.add(
            CustomFormat(None, key, key.upper(), (ReleaseTitleSpecification(term),))
        )
    pipeline.profiles.add(
        QualityProfile(
            None,
            "web",
            "Web",
            (QualityGroup(("hdtv-720p",)), QualityGroup(("webdl-1080p",))),
            None,
            {"dual": 60, "hevc": 50},
            min_format_score=100,
        )
    )
    pipeline.profiles.assign(target, "web")


def _search(
    pipeline: Pipeline, target: LibraryTarget, item: str, caplog: pytest.LogCaptureFixture
) -> tuple[AcquisitionRecord, str]:
    """The stored record, and the info-level line its search logged."""

    caplog.clear()
    with caplog.at_level(logging.INFO, logger="solarr.acquisition"):
        started = pipeline.service.start(target, (item,))
    (line,) = [
        entry.getMessage()
        for entry in caplog.records
        if entry.getMessage().startswith("automatic search for")
    ]
    return pipeline.service.get(started.id), line


def test_a_search_refused_on_score_names_the_release_that_scored_highest(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pipeline = _build_pipeline(tmp_path)
    _require_score(pipeline, FILM)
    _offer(
        pipeline,
        # Better seeded, and scored higher but of a lesser quality: neither is closest.
        ("Blade.Runner.1982.1080p.WEB-DL.x264-GRP", 900),
        ("Blade.Runner.1982.DUAL.720p.HDTV.x264-GRP", 500),
        ("Blade.Runner.1982.1080p.WEB-DL.x265-GRP", 5),
    )

    record, line = _search(pipeline, FILM, "default", caplog)

    assert record.search_failure is SearchFailure.NOTHING_ACCEPTED
    assert record.message == "3 releases found, none accepted"
    assert line.endswith(
        f"0 accepted; nothing grabbed: {record.message}; refused: "
        "3 below the custom-format minimum; "
        "closest: Blade.Runner.1982.1080p.WEB-DL.x265-GRP, custom-format score 50 "
        "(formats hevc) is below the 100 profile 'Web' requires"
    )


def test_mixed_refusals_are_counted_and_another_episode_is_never_the_closest(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pipeline = _build_pipeline(tmp_path)
    _require_score(pipeline, SHOW)
    _offer(
        pipeline,
        # Best quality, score and seeders, but not what was asked for.
        ("Show.Name.S01E07.DUAL.1080p.WEB-DL.x265-GRP", 900),
        ("Wrong.Show.S01E02.DUAL.1080p.WEB-DL.x265-GRP", 900),
        ("Show.Name.S01E08.DUAL.1080p.WEB-DL.x265-GRP", 900),
        ("Show.Name.S01E02.720p.HDTV.x264-GRP", 20),
        ("Show.Name.S01E02.CAM.x264-GRP", 30),
        ("Show.Name.S01E02.720p.HDTV.x264-OTHER", 10),
    )

    record, line = _search(pipeline, SHOW, "s01e02", caplog)

    assert record.message == "6 releases found, none accepted"
    assert line.endswith(
        f"0 accepted; nothing grabbed: {record.message}; refused: "
        "3 for other titles or episodes, "
        "2 below the custom-format minimum, 1 in a quality not in the profile; "
        "closest: Show.Name.S01E02.720p.HDTV.x264-GRP, "
        "custom-format score 0 is below the 100 profile 'Web' requires"
    )


def test_a_pack_is_closest_only_when_the_profile_refused_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pipeline = _build_pipeline(tmp_path)
    pipeline.store.replace_tv(
        replace(
            pipeline.store.tv_record(SHOW),
            episodes=tuple(
                EpisodeRecord(MediaItem(SHOW, f"s01e0{number}"), 1, number) for number in (1, 2, 3)
            ),
        )
    )
    pipeline = _build_pipeline(tmp_path, seed=False)
    _require_score(pipeline, SHOW)
    pack = ("Show.Name.S01.DUAL.1080p.WEB-DL.x265-GRP", 900)
    # An episode the library holds, but not the requested one.
    other = ("Show.Name.S01E03.DUAL.1080p.WEB-DL.x265-GRP", 900)
    episode = "Show.Name.S01E02.720p.HDTV.x264-GRP"
    _offer(pipeline, pack, other, (episode, 1))
    _, mixed = _search(pipeline, SHOW, "s01e02", caplog)
    _offer(pipeline, pack)
    _, alone = _search(pipeline, SHOW, "s01e02", caplog)

    assert "1 of a shape a search does not take" in mixed
    assert "1 for other titles or episodes" in mixed
    assert f"; closest: {episode}, custom-format score 0 " in mixed
    assert f"; refused: 1 of a shape a search does not take; closest: {pack[0]}, " in alone


def test_a_blocklisted_release_is_closest_only_when_nothing_else_is(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    blocked = "Blade.Runner.1982.1080p.WEB-DL.x264-GRP"
    entry = BlocklistEntry(
        "1",
        FILM,
        ("default",),
        ReleaseIdentity(blocked, "torrent", "controlled", 700),
        "bad encode",
        datetime(2026, 1, 2, tzinfo=UTC),
    )
    pipeline = _build_pipeline(tmp_path, seams=Seams(blocklist_for=lambda _target: (entry,)))
    _offer(pipeline, (blocked, 900), ("Blade.Runner.1982.CAM.x264-GRP", 1))

    _, mixed = _search(pipeline, FILM, "default", caplog)
    _offer(pipeline, (blocked, 900))
    _, alone = _search(pipeline, FILM, "default", caplog)

    assert mixed.endswith(
        "2 releases found, none accepted; refused: 1 blocklisted, 1 in a quality not in the profile; "
        "closest: Blade.Runner.1982.CAM.x264-GRP, quality CAM is not allowed by profile 'Any'"
    )
    assert alone.endswith(
        "1 release found, none accepted; refused: 1 blocklisted; "
        f"closest: {blocked}, release is blocklisted since 2026-01-02: bad encode"
    )


def test_only_other_titles_leave_no_closest_release(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pipeline = _build_pipeline(tmp_path)
    _offer(pipeline, ("Wrong.Film.1982.1080p.BluRay.x264-GRP", 9))

    record, line = _search(pipeline, FILM, "default", caplog)

    assert record.message == "1 release found, none accepted"
    assert line.endswith("; refused: 1 for other titles or episodes")


def test_a_search_with_no_releases_counts_the_indexers_that_did_not_answer(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pipeline = _build_pipeline(tmp_path, extra_indexers=[("flaky", "broken")])

    def search(call: ScriptedCall) -> object:
        return () if call.generation.instance == "controlled" else call.proceed()

    pipeline.channel.scripts[("*", "search")] = search

    record, line = _search(pipeline, FILM, "default", caplog)

    assert record.search_failure is SearchFailure.NO_CANDIDATES
    assert record.message == "no indexer returned candidates; 1 of 2 indexers unavailable"
    assert line.endswith(record.message)


def test_a_scheduled_search_logs_its_refusals_and_a_feed_pass_does_not(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pipeline = _build_pipeline(tmp_path)
    wrong = Release(
        "Wrong.Film.1982.1080p.BluRay.x264-GRP",
        "https://indexer.test/0.torrent",
        protocol="torrent",
    )
    _offer(pipeline, (wrong.title, 9))

    with caplog.at_level(logging.INFO, logger="solarr.acquisition"):
        pipeline.service.start(FILM, ("default",), quiet=True, candidates=((wrong, "controlled"),))
        assert not caplog.records
        pipeline.service.start(FILM, ("default",), quiet=True)

    (entry,) = caplog.records
    assert entry.getMessage().endswith("; refused: 1 for other titles or episodes")
